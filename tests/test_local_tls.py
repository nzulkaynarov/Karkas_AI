"""HTTPS on the local network: the server's own CA and a certificate for its addresses."""

from __future__ import annotations

import shutil
import stat
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services.local_tls import ensure_certificates
from tests.test_furnish_photos import TOKENS

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl missing")


def _text(cert: Path) -> str:
    return subprocess.run(
        ["openssl", "x509", "-noout", "-text", "-in", str(cert)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def test_certificate_covers_the_addresses_and_is_signed_by_the_ca(tmp_path: Path) -> None:
    tls = ensure_certificates(tmp_path / "tls", ["192.168.88.241", "umar14j.example.ts.net"])
    text = _text(tls.cert)
    assert "IP Address:192.168.88.241" in text and "DNS:umar14j.example.ts.net" in text
    assert "TLS Web Server Authentication" in text
    verify = subprocess.run(
        ["openssl", "verify", "-CAfile", str(tls.ca_cert), str(tls.cert)],
        capture_output=True,
        text=True,
    )
    assert verify.returncode == 0, verify.stderr
    # private keys are the owner's only
    for key in (tls.key, tls.ca_cert.with_suffix(".key")):
        assert stat.S_IMODE(key.stat().st_mode) == 0o600


def test_new_address_reissues_the_certificate_and_keeps_the_ca(tmp_path: Path) -> None:
    first = ensure_certificates(tmp_path, ["192.168.88.241"])
    ca_before, cert_before = first.ca_cert.read_bytes(), first.cert.read_bytes()
    same = ensure_certificates(tmp_path, ["192.168.88.241"])
    assert same.cert.read_bytes() == cert_before  # nothing changed: nothing re-issued
    moved = ensure_certificates(tmp_path, ["192.168.88.241", "100.65.202.127"])
    # devices that trust the CA keep trusting the portal
    assert moved.ca_cert.read_bytes() == ca_before
    assert "IP Address:100.65.202.127" in _text(moved.cert)


def test_ca_certificate_is_public_once_https_is_on(tmp_path: Path) -> None:
    (tmp_path / "02_WORK_IN_PROGRESS").mkdir()
    tls_dir = tmp_path / "tls"
    off = Settings(repo_root=tmp_path, auth_tokens=TOKENS, tls_dir=tls_dir)
    with TestClient(create_app(off)) as client:
        assert client.get("/karkas-ca.crt").status_code == 404
    ensure_certificates(tls_dir, ["127.0.0.1"])
    on = Settings(repo_root=tmp_path, auth_tokens=TOKENS, tls_dir=tls_dir, https_port=8443)
    with TestClient(create_app(on)) as client:
        res = client.get("/karkas-ca.crt")  # no login: installed before signing in
        assert res.status_code == 200
        assert res.content.startswith(b"-----BEGIN CERTIFICATE-----")
