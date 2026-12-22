"""The stock Pascal editor behind the portal sign-in: ГИП edits, everyone else views."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from karkas_ai.services.auth import SESSION_COOKIE, parse_tokens
from karkas_ai.services.pascal_gateway import create_gateway, viewer_may_open
from tests.test_furnish_photos import GUEST_TOKEN, TOKENS
from tests.test_proposals import FOREMAN_TOKEN, GIP_TOKEN

SEEN: list[httpx.Request] = []


class _Pascal(httpx.AsyncBaseTransport):
    """Stands in for Pascal's server; answers unread, as a network reply arrives."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        SEEN.append(request)
        body = f"pascal {request.method} {request.url.path}".encode()
        return httpx.Response(200, stream=httpx.ByteStream(body))


def _client() -> TestClient:
    SEEN.clear()
    app = create_gateway(
        upstream="http://pascal.test",
        project="yangibazar",
        tokens=parse_tokens(TOKENS),
        auth_enabled=True,
        portal_port=8443,
        transport=_Pascal(),
    )
    return TestClient(app, base_url="https://192.168.88.241:8444", follow_redirects=False)


def test_not_signed_in_goes_to_portal_sign_in_and_comes_back() -> None:
    with _client() as client:
        res = client.get("/project/yangibazar")
    assert res.status_code == 302
    assert res.headers["location"] == (
        "https://192.168.88.241:8443/?next=%2Fgo%2Fpascal%2Fproject%2Fyangibazar"
    )
    assert SEEN == []


def test_foreman_and_guest_only_view_the_project() -> None:
    for token in (FOREMAN_TOKEN, GUEST_TOKEN):
        with _client() as client:
            client.cookies.set(SESSION_COOKIE, token)
            assert client.get("/embed/yangibazar").text == "pascal GET /embed/yangibazar"
            assert client.get("/_next/static/chunk.js").status_code == 200
            editor = client.get("/project/yangibazar")
            assert editor.status_code == 302
            assert editor.headers["location"] == "/embed/yangibazar"
            assert client.post("/api/scenes", json={}).status_code == 403
            assert client.get("/api/scenes").status_code == 403
        assert [r.method for r in SEEN] == ["GET", "GET"]


def test_gip_edits_and_the_portal_session_stays_with_the_portal() -> None:
    with _client() as client:
        client.cookies.set(SESSION_COOKIE, GIP_TOKEN)
        assert client.get("/").headers["location"] == "/project/yangibazar"
        res = client.post("/api/scenes/yangibazar", json={"graph": {}})
    assert res.text == "pascal POST /api/scenes/yangibazar"
    sent = SEEN[-1]
    assert "cookie" not in sent.headers  # Pascal never sees the portal token
    assert sent.headers["x-forwarded-proto"] == "https"


def test_a_save_from_the_editors_own_page_is_pascals_own_and_another_sites_is_not() -> None:
    """Pascal refuses a write whose Origin is not its own address («Save failed (403)»)."""
    with _client() as client:
        client.cookies.set(SESSION_COOKIE, GIP_TOKEN)

        def seen_origin(origin: str) -> str:
            client.put("/api/scenes/yangibazar", json={}, headers={"Origin": origin})
            return SEEN[-1].headers["origin"]

        assert seen_origin("https://192.168.88.241:8444") == "http://pascal.test"
        for foreign in (
            "https://evil.example",
            "https://192.168.88.241:8443",
            "http://192.168.88.241:8444",
            "https://192.168.88.241:8444.evil.example",
            "null",
        ):
            assert seen_origin(foreign) == foreign


def test_viewer_rule() -> None:
    assert viewer_may_open("GET", "/embed/yangibazar")
    assert viewer_may_open("GET", "/icons/scene.webp")
    assert not viewer_may_open("POST", "/embed/yangibazar")
    assert not viewer_may_open("GET", "/settings")
    assert not viewer_may_open("GET", "/api/scenes/yangibazar")
    assert viewer_may_open("GET", "/api/artifacts/" + "ab" * 32)
    assert not viewer_may_open("PUT", "/api/artifacts/" + "ab" * 32)


def test_portal_says_where_pascal_is_and_returns_there_after_sign_in(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from karkas_ai.app import create_app
    from karkas_ai.config import Settings

    (tmp_path / "02_WORK_IN_PROGRESS").mkdir()
    cfg = Settings(repo_root=tmp_path, auth_tokens=TOKENS, https_port=8443, pascal_port=8444)
    with TestClient(create_app(cfg), base_url="https://192.168.88.241:8443") as client:
        gip = client.get("/api/pascal", headers={"Authorization": f"Bearer {GIP_TOKEN}"}).json()
        foreman = client.get(
            "/api/pascal", headers={"Authorization": f"Bearer {FOREMAN_TOKEN}"}
        ).json()
        back = client.get("/go/pascal/project/yangibazar", follow_redirects=False)
    assert gip["available"] and gip["can_edit"] and gip["port"] == 8444
    assert not foreman["can_edit"] and foreman["viewer_path"] == "/embed/yangibazar"
    assert back.headers["location"] == "https://192.168.88.241:8444/project/yangibazar"


def test_a_member_who_may_edit_the_model_gets_the_editor() -> None:
    """A team member's portal session counts; who edits is the portal's decision."""
    from karkas_ai.services import team
    from karkas_ai.services.auth import Principal

    members = {
        "lead-session": Principal(
            name="Камила", role="foreman", acts_for=("domain:design",), access="section"
        ),
        "executor-session": Principal(
            name="Сардор", role="foreman", acts_for=("domain:design",), access="executor"
        ),
    }
    SEEN.clear()
    app = create_gateway(
        upstream="http://pascal.test",
        project="yangibazar",
        tokens=parse_tokens(TOKENS),
        auth_enabled=True,
        portal_port=8443,
        transport=_Pascal(),
        session=members.get,
        may_edit=lambda who: team.may_edit_model(who, frozenset({"design"})),
    )
    with TestClient(app, base_url="https://192.168.88.241:8444", follow_redirects=False) as c:
        c.cookies.set(SESSION_COOKIE, "lead-session")
        assert c.get("/project/yangibazar").text == "pascal GET /project/yangibazar"
        assert c.post("/api/scenes", json={}).status_code == 200
        c.cookies.set(SESSION_COOKIE, "executor-session")
        assert c.get("/project/yangibazar").headers["location"] == "/embed/yangibazar"
        assert c.post("/api/scenes", json={}).status_code == 403
