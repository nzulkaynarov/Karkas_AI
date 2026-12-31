"""Token authentication and role-based access policy for Karkas Desk.

Roles (ascending privileges):
  guest   — read-only access to the workspace, packages, budget and files;
  foreman — field role (прораб / мастер): RFCs and issues, assignment steps (deciding the
            ones they approve), intake/LiDAR uploads, AI chat and instructions, voice webhook;
  gip     — chief engineer (ГИП): builds, Sign-Off, rebuilds, base-geometry changes.

Tokens are configured in KARKAS_AUTH_TOKENS as `role:Display Name:token` entries
separated by `;`. Clients authenticate with `Authorization: Bearer <token>` or with the
HttpOnly session cookie set by POST /api/auth/login (needed for <img>/<a> downloads).

The policy is default-deny: any /api route not listed as public requires a guest token
for GET/HEAD (assignments and the ИИ-ГИП desk: foreman) and the gip role for other
methods unless explicitly relaxed below.
"""

from __future__ import annotations

import hmac
import re
from dataclasses import dataclass
from typing import Literal

Role = Literal["guest", "foreman", "gip"]
ROLE_RANK: dict[str, int] = {"guest": 0, "foreman": 1, "gip": 2}
ROLE_LABELS: dict[str, str] = {"guest": "Заказчик", "foreman": "Прораб / мастер", "gip": "ГИП"}
SESSION_COOKIE = "karkas_session"
MIN_TOKEN_LENGTH = 24


@dataclass(frozen=True)
class Principal:
    name: str
    role: Role
    # Own party for a non-human participant (the ИИ-ГИП); people are parties by role.
    party: str | None = None
    # A team member who signed in by a personal link (services/team.py): their own party
    # is `member:<id>`; they also act for their sections and for those they enter for.
    member_id: int | None = None
    acts_for: tuple[str, ...] = ()
    # Participants without access this member enters for (`member:<id>`).
    enters_for: tuple[str, ...] = ()
    level_label: str | None = None
    # The member's access level key (services/team.py LEVELS), None for .env tokens.
    access: str | None = None

    def has_role(self, required: str) -> bool:
        return ROLE_RANK[self.role] >= ROLE_RANK[required]


class AuthConfigError(ValueError):
    """Raised when KARKAS_AUTH_TOKENS is malformed."""


def parse_tokens(raw: str) -> dict[str, Principal]:
    """Parse `role:Name:token;role:Name:token` into a token -> Principal mapping."""
    tokens: dict[str, Principal] = {}
    for chunk in raw.split(";"):
        item = chunk.strip()
        if not item:
            continue
        try:
            role, rest = item.split(":", 1)
            name, token = rest.rsplit(":", 1)
        except ValueError as exc:
            raise AuthConfigError(
                "KARKAS_AUTH_TOKENS entry must look like 'role:Name:token'"
            ) from exc
        role = role.strip()
        name = name.strip()
        token = token.strip()
        if role not in ROLE_RANK:
            raise AuthConfigError(f"Unknown role '{role}' in KARKAS_AUTH_TOKENS")
        if len(token) < MIN_TOKEN_LENGTH:
            raise AuthConfigError(
                f"Token for '{name}' is shorter than {MIN_TOKEN_LENGTH} characters"
            )
        if not name:
            raise AuthConfigError("Token entry has an empty display name")
        tokens[token] = Principal(name=name, role=role)  # type: ignore[arg-type]
    return tokens


def lookup_token(tokens: dict[str, Principal], candidate: str | None) -> Principal | None:
    """Constant-time token lookup."""
    if not candidate:
        return None
    found: Principal | None = None
    for token, principal in tokens.items():
        if hmac.compare_digest(token.encode(), candidate.encode()):
            found = principal
    return found


# --- Access policy -------------------------------------------------------------------

_PUBLIC_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("GET", re.compile(r"^/api/health$")),
    # Who is at work, for the deploy script: the handler answers loopback only.
    ("GET", re.compile(r"^/api/ops/activity$")),
    # The deploy script announces or withdraws a restart: the handler answers loopback only.
    ("PUT", re.compile(r"^/api/ops/restart$")),
    ("DELETE", re.compile(r"^/api/ops/restart$")),
    ("GET", re.compile(r"^/api/status/[^/]+/[^/]+$")),
    ("POST", re.compile(r"^/api/auth/(login|logout)$")),
    ("GET", re.compile(r"^/api/auth/me$")),
    # A personal invitation link: what it is for, and signing in with it.
    ("GET", re.compile(r"^/api/auth/invite/[A-Za-z0-9_-]+$")),
    ("POST", re.compile(r"^/api/auth/join$")),
    # The link of an album handed over: its page and its sheets, for the one who holds the link.
    ("GET", re.compile(r"^/api/site/[A-Za-z0-9_-]+(/album)?$")),
)

_FOREMAN_WRITE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("POST", re.compile(r"^/api/rfcs$")),
    ("PATCH", re.compile(r"^/api/rfcs/[^/]+$")),
    ("POST", re.compile(r"^/api/issues$")),
    ("POST", re.compile(r"^/api/issues/\d+/comments$")),
    ("POST", re.compile(r"^/api/issues/\d+/proposals$")),
    ("POST", re.compile(r"^/api/issues/\d+/proposals/\d+/summary$")),
    ("POST", re.compile(r"^/api/issues/\d+/assist$")),
    ("PATCH", re.compile(r"^/api/issues/\d+$")),
    ("POST", re.compile(r"^/api/intake/upload$")),
    # A base file returned from a person's editor: kept and compared, the base unchanged.
    ("POST", re.compile(r"^/api/base/returns$")),
    # A section back from its specialist: kept and compared, the table unchanged.
    ("POST", re.compile(r"^/api/section/returns$")),
    # An object of the plot back from its author: measured and compared, the plot unchanged.
    ("POST", re.compile(r"^/api/objects/returns$")),
    # An album of a release marked as handed over, or the mark taken away.
    ("POST", re.compile(r"^/api/handed$")),
    ("DELETE", re.compile(r"^/api/handed/\w+/\d+$")),
    ("POST", re.compile(r"^/api/handed/\w+/link$")),
    ("POST", re.compile(r"^/api/lidar/upload$")),
    ("POST", re.compile(r"^/api/lidar/demo$")),
    ("POST", re.compile(r"^/api/ai/chat$")),
    ("POST", re.compile(r"^/api/ai/heard$")),
    ("POST", re.compile(r"^/api/webhooks/field-voice-rfc$")),
    ("POST", re.compile(r"^/api/packages/[^/]+/verify-bom$")),
    ("POST", re.compile(r"^/api/tasks/\d+/inputs/confirm$")),
    ("POST", re.compile(r"^/api/tasks/\d+/results$")),
    ("POST", re.compile(r"^/api/tasks/\d+/views$")),
    # The approver decides: the store lets only the assignment's approver party through.
    ("POST", re.compile(r"^/api/tasks/\d+/(approve|return)$")),
    # Step 8: the store lets only the outside party, or who enters for it, through.
    ("POST", re.compile(r"^/api/tasks/\d+/sign$")),
    ("POST", re.compile(r"^/api/object/gates/[a-z_]+/sign$")),
    ("POST", re.compile(r"^/api/ai/assignments(/\d+/retry)?$")),
    ("POST", re.compile(r"^/api/tasks/\d+/comments$")),
    # Entered for a participant without access: the store lets only their proxy through.
    ("POST", re.compile(r"^/api/tasks/\d+/proxy$")),
    # Each person's own notifications and settings (the store keys them by the person).
    ("POST", re.compile(r"^/api/notifications/(read|self|telegram/link|telegram/unlink)$")),
    ("PUT", re.compile(r"^/api/notifications/prefs$")),
)

# What only the one who leads the object reads.
_GIP_READ_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    # An edit of the object template the portal refused (plan К2).
    ("GET", re.compile(r"^/api/object/template$")),
)

# Internal work of the team: not shown to the client (guest).
_FOREMAN_READ_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("GET", re.compile(r"^/api/tasks(/.*)?$")),
    ("GET", re.compile(r"^/api/signatures/\d+/proof/[^/]+$")),
    ("GET", re.compile(r"^/api/ai/desk$")),
    ("GET", re.compile(r"^/api/ai/routines$")),
    ("GET", re.compile(r"^/api/notifications$")),
    ("GET", re.compile(r"^/api/object/(stage|awaiting-signature)$")),
    ("GET", re.compile(r"^/api/object/gates/[a-z_]+(/packages/\d+/(inventory|files/\d+/\d+))?$")),
    ("GET", re.compile(r"^/api/team$")),
    ("GET", re.compile(r"^/api/base/returns(/\d+(/file|/view)?)?$")),
    # The files people take into their own programs, and what came back.
    ("GET", re.compile(r"^/api/work-files(/file/[^/]+)?$")),
    ("GET", re.compile(r"^/api/section/returns/\d+(/file/[^/]+)?$")),
    # The objects of the plot: their files and the files of a return that waits.
    ("GET", re.compile(r"^/api/objects(/scene|/returns/\d+/file/[^/]+|/file/[^/]+/[^/]+)?$")),
    # The releases the ГИП approved: the team reads them, only the ГИП makes one.
    ("GET", re.compile(r"^/api/releases(/next|/\d+(/file/.+|/compare/\d+|/album/\w+)?)?$")),
    # The first screen by what a person does, and the list to buy by the latest release.
    ("GET", re.compile(r"^/api/(start|purchase/xlsx)$")),
    # The link of an album handed over, as a code a phone's camera reads.
    ("GET", re.compile(r"^/api/handed/\w+/code$")),
    # The models as they stand today and their views: the client sees those of a release
    # (`/api/shown`). No end of line in the rule: whatever follows the folder is closed too.
    ("GET", re.compile(r"^/api/geometry/files")),
    # Finishes and their quantities are the team's work until the client is shown them.
    ("GET", re.compile(r"^/api/design/materials$")),
)


# The reviewer (independent control, expertise, a state body) reads the whole object but
# writes only what checking needs: issues, confirming inputs, and their own decision.
_REVIEWER_WRITE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("POST", re.compile(r"^/api/auth/(login|logout|join)$")),
    ("POST", re.compile(r"^/api/issues$")),
    ("POST", re.compile(r"^/api/issues/\d+/comments$")),
    ("PATCH", re.compile(r"^/api/issues/\d+$")),
    ("POST", re.compile(r"^/api/tasks/\d+/inputs/confirm$")),
    ("POST", re.compile(r"^/api/tasks/\d+/sign$")),
    ("POST", re.compile(r"^/api/object/gates/[a-z_]+/sign$")),
    ("POST", re.compile(r"^/api/notifications/(read|self|telegram/link|telegram/unlink)$")),
    ("PUT", re.compile(r"^/api/notifications/prefs$")),
)


def access_allows(principal: Principal, method: str, path: str) -> bool:
    """What the member's access level narrows beyond their portal role."""
    method = "GET" if method == "HEAD" else method.upper()
    if principal.access != "reviewer" or method in ("GET", "OPTIONS"):
        return True
    if not path.startswith("/api/"):
        return True
    return _matches(_REVIEWER_WRITE_RULES, method, path)


def _matches(rules: tuple[tuple[str, re.Pattern[str]], ...], method: str, path: str) -> bool:
    return any(m == method and rx.match(path) for m, rx in rules)


def required_role(method: str, path: str) -> str | None:
    """Return the minimal role for a request, or None when it is public."""
    method = "GET" if method == "HEAD" else method.upper()
    if method == "OPTIONS":
        return None
    if not path.startswith("/api/"):
        # SPA shell, static assets and the printed-QR status page stay public.
        return None
    if _matches(_PUBLIC_RULES, method, path):
        return None
    if method == "GET":
        if _matches(_GIP_READ_RULES, method, path):
            return "gip"
        return "foreman" if _matches(_FOREMAN_READ_RULES, method, path) else "guest"
    if _matches(_FOREMAN_WRITE_RULES, method, path):
        return "foreman"
    return "gip"
