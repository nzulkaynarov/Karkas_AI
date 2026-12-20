"""HTTPS for the portal on the local network, with certificates made by `openssl`.

The Pascal editor and viewer need a secure page (https): over plain http on a network address
the browser withholds what Pascal needs and the 3D scene stays empty. With no public domain for
a trusted certificate, the server keeps its own small certificate authority: one CA (10
years) signs a server certificate for every address the portal is reached by (LAN IP,
Tailscale IP and name, localhost). Installing `ca.crt` once on a device makes the browser
trust the portal; without it the browser warns once and can still proceed.

The server certificate is re-issued when the address list changes or it nears expiry
(397 days: Apple devices refuse longer-lived server certificates). Keys stay in the TLS
directory, outside Git, readable by the owner only.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path

CA_DAYS = 3650
SERVER_DAYS = 397
RENEW_BEFORE_S = 30 * 24 * 3600
CA_NAME = "Karkas Desk local CA"


class LocalTlsError(RuntimeError):
    """The certificates could not be made (openssl missing or failing)."""


@dataclass(frozen=True)
class TlsFiles:
    ca_cert: Path
    cert: Path
    key: Path
    hosts: tuple[str, ...]


def detect_hosts() -> list[str]:
    """Addresses the portal is reached by: this machine's IPs and names, Tailscale's name."""
    hosts = ["localhost", "127.0.0.1", socket.gethostname()]
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=5)
        hosts += out.stdout.split()
    except (OSError, subprocess.SubprocessError):
        pass
    if shutil.which("tailscale"):
        try:
            out = subprocess.run(
                ["tailscale", "status", "--json"], capture_output=True, text=True, timeout=5
            )
            name = json.loads(out.stdout).get("Self", {}).get("DNSName", "").rstrip(".")
            if name:
                hosts.append(name)
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    # IPv6 link-local and duplicates are of no use in a certificate
    seen: list[str] = []
    for host in hosts:
        if host and host not in seen and not host.lower().startswith("fe80"):
            seen.append(host)
    return seen


def _san(hosts: list[str]) -> str:
    entries = []
    for host in hosts:
        try:
            ip_address(host)
            entries.append(f"IP:{host}")
        except ValueError:
            entries.append(f"DNS:{host}")
    return ",".join(entries)


def _openssl(*args: str) -> None:
    exe = shutil.which("openssl")
    if exe is None:
        raise LocalTlsError("openssl не найден: HTTPS для портала не настроить.")
    proc = subprocess.run([exe, *args], capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise LocalTlsError(f"openssl {args[0]}: {proc.stderr.strip()[-400:]}")


def _expires_soon(cert: Path) -> bool:
    exe = shutil.which("openssl") or "openssl"
    proc = subprocess.run(
        [exe, "x509", "-checkend", str(RENEW_BEFORE_S), "-noout", "-in", str(cert)],
        capture_output=True,
        timeout=30,
    )
    return proc.returncode != 0


def ensure_certificates(tls_dir: Path, hosts: list[str]) -> TlsFiles:
    """Make the CA once and a server certificate for `hosts`; re-issue it when needed."""
    tls_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(tls_dir, 0o700)
    ca_key, ca_cert = tls_dir / "ca.key", tls_dir / "ca.crt"
    key, cert, hosts_file = tls_dir / "server.key", tls_dir / "server.crt", tls_dir / "hosts.json"

    if not (ca_key.is_file() and ca_cert.is_file()):
        _openssl(
            "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256",
            "-keyout", str(ca_key), "-out", str(ca_cert), "-days", str(CA_DAYS),
            "-subj", f"/CN={CA_NAME}",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign",
        )  # fmt: skip
        os.chmod(ca_key, 0o600)
        cert.unlink(missing_ok=True)  # signed by an older CA

    issued_for = json.loads(hosts_file.read_text()) if hosts_file.is_file() else None
    if not cert.is_file() or not key.is_file() or issued_for != hosts or _expires_soon(cert):
        csr, ext = tls_dir / "server.csr", tls_dir / "server.ext"
        ext.write_text(
            f"subjectAltName={_san(hosts)}\n"
            "basicConstraints=CA:FALSE\n"
            "keyUsage=critical,digitalSignature,keyEncipherment\n"
            "extendedKeyUsage=serverAuth\n"
        )
        _openssl(
            "req", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(csr),
            "-subj", f"/CN={hosts[0]}",
        )  # fmt: skip
        os.chmod(key, 0o600)
        _openssl(
            "x509", "-req", "-in", str(csr), "-CA", str(ca_cert), "-CAkey", str(ca_key),
            "-CAcreateserial", "-out", str(cert), "-days", str(SERVER_DAYS), "-sha256",
            "-extfile", str(ext),
        )  # fmt: skip
        csr.unlink(missing_ok=True)
        ext.unlink(missing_ok=True)
        hosts_file.write_text(json.dumps(hosts))
    return TlsFiles(ca_cert=ca_cert, cert=cert, key=key, hosts=tuple(hosts))
