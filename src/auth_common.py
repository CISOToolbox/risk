# -----------------------------------------------------------------------------
# Generated file - do not edit.
# It is overwritten at every release; a change made here is lost.
# See CONTRIBUTING.md.
# -----------------------------------------------------------------------------
"""Shared auth module for CISO Toolbox backend modules.

An identical copy of this file ships in every module's src/ directory.
Do NOT edit the per-module copies: open an issue describing the change.

Supports three modes:
  - **pilot** (AUTH_MODE=pilot, default): Suite-integrated. JWT cookie set by
    Pilot, per-module permissions in the JWT `permissions` dict.
  - **standalone** (AUTH_MODE=standalone): Own login flow via AUTH_TOKEN.
    The module's own `users` table is the source of truth: the first account
    is the admin, every other one awaits an admin's approval, and the role is
    read from the table on every request (see `standalone_sign_in`).
  - **none** (AUTH_MODE=none): Authentication DISABLED — every route is served
    as admin. Dev/test only, and the ONLY way to run without a credential:
    `assert_auth_posture()` refuses to boot if the mode's credential is missing
    in any other mode, so an unconfigured production can never silently open up.

THE `None` CONTRACT — read this before writing an endpoint
----------------------------------------------------------
`get_current_user()` returns `Optional[User]`, and `None` has exactly ONE
meaning: **authentication is disabled** (`auth_enabled()` is False, i.e.
AUTH_MODE=none). It NEVER means "anonymous caller" — a caller with no
valid session gets a 401 raised inside the dependency and never reaches
the handler at all. So, in a handler body:

    auth_enabled() is False  <=>  user is None  <=>  caller is admin

Two mistakes follow from forgetting this, and both are real bugs we shipped:

  * treating `None` as unauthenticated — `if user is None: raise 401` locks
    every caller out in AUTH_MODE=none (AUTH-02, 26 endpoints);
  * reading `user.<attr>` with no guard — `AttributeError` -> 500 in
    AUTH_MODE=none (AUTH-02 follow-up, 42 accesses in `watch`).

The rules, in order of preference:

  1. Test the posture, not the sentinel: `auth_enabled()` /
     `require_admin(user)` / `require_min_role(user, ...)` /
     `get_module_role(user)` all handle `None` correctly. Prefer them.
  2. Need a value off the user? Use the ownership idiom
     `user.id if user else None` (~270 sites do; see `owner_id` columns).
     Consequence, accepted: objects created in AUTH_MODE=none have NO owner.
  3. Need a real identity (a NOT NULL owner_id/user_id FK)? Call
     `require_identity(user)` — it answers a clear 503 instead of a 500.
  4. Want a 401 for an anonymous caller? You already have it: the
     dependency raised it. Do not re-check.

`tests/test_auth_sentinel.py` enforces 1 and the absence of the two
mistakes above across the 9 modules.

Configuration (env vars read at import time):
  JWT_SECRET, AUTH_MODE, AUTH_TOKEN, MODULE_COOKIE, MODULE_NAME

JWT_SECRET is never used as a signing key directly: every key is derived
per module with HKDF (see below), so a module only ever holds the key of
its own trust domain.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Request
import jwt
from jwt.exceptions import InvalidTokenError as JWTError
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.models import User

# ── Configuration (read once at import) ──────────────────────────
JWT_SECRET = os.getenv("JWT_SECRET", "")
# Minimum length for the root session secret, checked in
# assert_auth_posture(). Mirrors crypto.py's _MIN_KEY_LEN so the two
# credentials cannot drift apart in strength.
_MIN_JWT_SECRET_LEN = 32
JWT_ALGORITHM = "HS256"


def _session_ttl_hours() -> int:
    """Session lifetime in hours, from JWT_EXPIRY_HOURS (default 24).

    A stateless JWT cannot be revoked before it expires, so this is the upper
    bound on how long a deleted or downgraded account keeps module access.
    Tighten it (e.g. 4–8h) to shrink that window at the cost of more frequent
    re-authentication; the default preserves the historical 24h. Clamped to a
    sane 1h–7d range, and falls back to 24 on a non-numeric value rather than
    refusing to boot over a typo."""
    try:
        return min(168, max(1, int(os.getenv("JWT_EXPIRY_HOURS", "24"))))
    except ValueError:
        return 24


JWT_EXPIRY_HOURS = _session_ttl_hours()
AUTH_MODE = os.getenv("AUTH_MODE", "pilot")
AUTH_TOKEN = os.getenv("AUTH_TOKEN", "")
MODULE_COOKIE = os.getenv("MODULE_COOKIE", "module_token")
MODULE_NAME = os.getenv("MODULE_NAME", "")


# ── Per-module key derivation (HKDF) + issuer / audience ─────────
# AUTH-01. Two layers, and BOTH are needed:
#
#  1. iss/aud claims scope a token to one trust domain (a standalone
#     `watch` token replayed on `risk` fails audience verification).
#  2. The SIGNING KEY itself is derived per module — HKDF-SHA256 over
#     JWT_SECRET with info = the token audience. Claims alone were not
#     enough: all 9 modules held the same raw JWT_SECRET, so compromising
#     the least sensitive module handed the attacker the key to forge a
#     token with ANY iss/aud for the eight others. With derivation, a
#     module only ever holds `HKDF(JWT_SECRET, "ciso-module:<its name>")`
#     and HKDF is one-way: that key yields nothing about JWT_SECRET nor
#     about any sibling's key.
#
# Trust domains:
#   - pilot mode:      Pilot is the only issuer (iss="ciso-pilot") but it
#     mints ONE TOKEN PER MODULE, each signed with that module's derived
#     key and scoped to it (aud="ciso-module:<module>"), dropped in that
#     module's own cookie (see module_cookie_name / path=/<module>/ in
#     pilot/src/routes/auth.py). SSO is preserved — a single login still
#     opens every module — without any module holding a suite-wide key.
#   - standalone/none: the module issues for itself only
#     (iss="ciso-<module>", aud="ciso-module:<module>"), same derived key.
#
# The suite-wide audience "ciso-suite" now exists ONLY for Pilot's own
# session cookie, which no module accepts.
# Tokens minted before this change do not verify (different key) —
# existing sessions must log in again (cookies max out at 24h anyway).
JWT_ISSUER_PILOT = "ciso-pilot"
JWT_HKDF_SALT = b"ciso-suite/jwt-key/v1"


def _hkdf_sha256(secret: bytes, salt: bytes, info: bytes, length: int = 32) -> bytes:
    """HKDF-SHA256 (RFC 5869 extract-then-expand), stdlib only.

    Kept dependency-free on purpose: this file is copied verbatim into
    every module image, and key derivation must not hinge on an optional
    transitive package. Cross-checked against
    cryptography.hazmat.primitives.kdf.hkdf.HKDF in the test suite.
    """
    prk = hmac.new(salt, secret, hashlib.sha256).digest()
    out = b""
    block = b""
    counter = 1
    while len(out) < length:
        block = hmac.new(prk, block + info + bytes([counter]), hashlib.sha256).digest()
        out += block
        counter += 1
    return out[:length]


def derive_jwt_key(secret: str, info: str) -> bytes:
    """Signing key for one trust domain. `info` is the token audience."""
    if not secret:
        return b""
    return _hkdf_sha256(secret.encode(), JWT_HKDF_SALT, info.encode())


def module_audience(module: str) -> str:
    """Audience claim of a token addressed to `module`. Also the HKDF info
    string — the rule is: the signing key is derived with info = audience."""
    return f"ciso-module:{module or 'module'}"


def module_cookie_name(module: str) -> str:
    """Cookie carrying `module`'s session in pilot mode. Convention shared
    with Pilot (pilot/src/auth.py) — Pilot sets it, the module reads it.
    Keep the two in sync or the module 401s on every request."""
    return f"{module}_token"


TOKEN_AUDIENCE = module_audience(MODULE_NAME)
TOKEN_ISSUER = JWT_ISSUER_PILOT if AUTH_MODE == "pilot" else f"ciso-{MODULE_NAME or 'module'}"
JWT_KEY = derive_jwt_key(JWT_SECRET, TOKEN_AUDIENCE)

# In pilot mode the cookie is the per-module one Pilot sets (scoped to
# /<module>/ at the edge); MODULE_COOKIE only names the standalone cookie.
COOKIE_NAME = module_cookie_name(MODULE_NAME) if AUTH_MODE == "pilot" else MODULE_COOKIE


# ── Auth state ───────────────────────────────────────────────────

def auth_enabled() -> bool:
    """Is any identity actually being verified?

    THE authoritative predicate for the auth posture, and the one to branch
    on. False means AUTH_MODE=none (dev/test) — every route is served as
    admin and `get_current_user()` yields `None`. See "THE `None` CONTRACT"
    at the top of this module: `not auth_enabled()` is the *cause*,
    `user is None` is only its visible effect. Branch on the cause.
    """
    if AUTH_MODE == "none":
        return False
    if AUTH_MODE == "standalone":
        return bool(AUTH_TOKEN)
    return bool(JWT_SECRET)


def assert_auth_posture() -> None:
    """Fail closed unless no-auth is explicitly opted into. Call once at
    application startup.

    Running with authentication disabled is a deliberate dev/test convenience
    and MUST be requested explicitly via AUTH_MODE=none. In any other mode an
    empty credential (JWT_SECRET in pilot mode, AUTH_TOKEN in standalone) would
    make `auth_enabled()` False and serve every route as admin — a silent
    production footgun. Refuse to boot in that grey area instead of opening up.
    """
    if AUTH_MODE == "none":
        return
    if not auth_enabled():
        cred = "AUTH_TOKEN" if AUTH_MODE == "standalone" else "JWT_SECRET"
        raise RuntimeError(
            f"{cred} is empty but AUTH_MODE is '{AUTH_MODE}', not 'none'. "
            f"Set {cred} to enable authentication (production), or set "
            "AUTH_MODE=none to run without authentication (test only). "
            "Refusing to start."
        )
    # Non-empty was the only bar, so "admin123" booted happily. HS256 module
    # cookies are offline-crackable against a weak secret — and the HKDF `info`
    # strings that derive each module's key are public in this very file, so
    # recovering the root secret forges admin tokens for all nine modules at
    # once. Same floor crypto.py already enforces on ENCRYPTION_KEY.
    if JWT_SECRET and len(JWT_SECRET) < _MIN_JWT_SECRET_LEN:
        raise RuntimeError(
            f"JWT_SECRET is too short ({len(JWT_SECRET)} chars): minimum "
            f"{_MIN_JWT_SECRET_LEN}. It is the root secret every module's "
            "session key is derived from — generate one with "
            "`openssl rand -hex 32`. Refusing to start."
        )
    if AUTH_MODE == "pilot" and not MODULE_NAME:
        # Without MODULE_NAME the module cannot know which derived key and
        # which cookie Pilot minted for it: every request would 401 with no
        # usable diagnostic. Fail at boot with the real cause instead.
        raise RuntimeError(
            "MODULE_NAME is empty but AUTH_MODE is 'pilot'. It selects the "
            "per-module JWT key and session cookie Pilot issues for this "
            "module — set it to the module's short name (e.g. 'risk'). "
            "Refusing to start."
        )


# ── JWT ──────────────────────────────────────────────────────────

def create_jwt(user_id: str, email: str, role: str, permissions: dict | None = None) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "permissions": permissions or {},
        "iss": TOKEN_ISSUER,
        "aud": TOKEN_AUDIENCE,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRY_HOURS),
    }
    return jwt.encode(payload, JWT_KEY, algorithm=JWT_ALGORITHM)


def decode_jwt(token: str) -> dict:
    # JWT_KEY (not JWT_SECRET) is what enforces the compartmentalization:
    # a token signed for another module — or with the raw shared secret —
    # fails signature verification here. The audience/issuer check on top
    # keeps pilot and standalone tokens from crossing over. Any failure
    # raises an InvalidTokenError subclass → mapped to 401 by callers.
    return jwt.decode(
        token,
        JWT_KEY,
        algorithms=[JWT_ALGORITHM],
        audience=TOKEN_AUDIENCE,
        issuer=TOKEN_ISSUER,
    )



# ── Upstream revocation check (pilot mode) ───────────────────────
#
# Module sessions are stateless JWTs good for 24h, and nothing used to consult
# Pilot about them: _sync_user_from_jwt below rebuilt the local row from the
# token's claims alone. Deleting or demoting an account in Pilot therefore
# changed nothing until the cookie expired — up to a day of retained access,
# with the permissions frozen at mint time. Pilot's own _resolve_user has
# always refused a token whose user row is gone; this gives the modules the
# same check, over the service-token channel that already exists for the
# other direction.
#
# Pilot answers with the account's current state: whether it is active, its
# global role and its role in this module. The token's claims are lowered to
# that state (see _clamp_to_upstream), never raised: a demotion applies within
# _REVOCATION_TTL, a promotion with the next sign-in, as before.
#
# Cached, because this sits on the request path: one lookup per identity per
# _REVOCATION_TTL, not one per request — except for a token newer than the one
# the verdict was cached for: Pilot mints new cookies at each sign-in, and a
# promoted account must not be held to the verdict of its previous token.
#
# Failure policy is deliberately fail-OPEN, and that is a trade-off worth
# stating. Failing closed would make every module unusable whenever Pilot is
# briefly unavailable — turning a Pilot restart into a suite-wide outage. An
# unreachable Pilot leaves us exactly where we were before this check existed,
# so the transient degradation is "as bad as yesterday", never worse. The
# negative answer, the one that matters, is only ever produced by Pilot itself.
_PILOT_URL = os.getenv("PILOT_URL", "")
_SERVICE_TOKEN = os.getenv("SERVICE_TOKEN", "")
_REVOCATION_TTL = int(os.getenv("REVOCATION_CHECK_TTL_SECONDS", "300"))
_revocation_cache: dict[str, tuple[float, dict, float]] = {}


def _revocation_check_enabled() -> bool:
    """Only in pilot mode, and only when the channel is actually configured.

    In standalone mode the module owns its user table — there is no upstream to
    ask. With AUTH_MODE=none there is no identity at all.
    """
    return AUTH_MODE == "pilot" and bool(_PILOT_URL) and bool(_SERVICE_TOKEN)


async def _upstream_status(email: str, token_exp: float = 0) -> Optional[dict]:
    """Pilot's current verdict on `email`, or None when there is none to apply.

    `token_exp` is the expiry of the session token being checked: a cached
    verdict is reused only for a token no newer than the one it was fetched for.

    The verdict is `{"active": bool, "role": str, "module_role": str | None}`;
    `module_role` is None when Pilot does not send it (an older Pilot).
    None overall means: check disabled, Pilot unreachable, or an answer that
    is not a verdict — keep the token's claims.
    """
    if not _revocation_check_enabled() or not email:
        return None

    import time

    now = time.time()
    hit = _revocation_cache.get(email)
    if hit and now - hit[0] < _REVOCATION_TTL and token_exp <= hit[2]:
        return hit[1]

    import httpx

    try:
        async with httpx.AsyncClient(timeout=3.0, follow_redirects=False) as client:
            resp = await client.get(
                f"{_PILOT_URL.rstrip('/')}/api/internal/users/status",
                params={"email": email, "module": MODULE_NAME},
                headers={"X-Service-Token": _SERVICE_TOKEN},
            )
        if resp.status_code != 200:
            # Pilot answered, but not with a verdict (misconfigured token,
            # endpoint absent on an older Pilot). Not a revocation.
            return None
        data = resp.json()
        module_role = data.get("module_role")
        status = {
            "active": bool(data.get("active")),
            "role": str(data.get("role") or ""),
            "module_role": module_role if isinstance(module_role, str) else None,
        }
    except Exception:
        # Unreachable: keep serving, and retry on the next request rather than
        # caching a verdict we did not actually get.
        return None

    _revocation_cache[email] = (now, status, token_exp)
    return status


def _role_rank(role: str) -> float:
    """Position of `role` in this module's ladder, -1 when it grants nothing.

    A read-only role the ladder does not list (a "reader" or a "triager"
    stored before a ladder changed) still reads, as before this check: it
    ranks below every role of the ladder.
    """
    ladder = MODULE_ROLES.get(MODULE_NAME, ())
    if role in ladder:
        return ladder.index(role)
    return -0.5 if role in VIEWER_MODULE_ROLES else -1


def _clamp_to_upstream(payload: dict, status: dict) -> tuple[dict, str]:
    """The token's claims lowered to Pilot's current state, and the module role.

    Global role: in a module it only matters as "admin" (admin everywhere,
    `user.role == "admin"` checks), so a token minted for an admin whom Pilot
    no longer holds as one takes Pilot's role. Any other difference only
    changes the module role, handled next.

    Module role: the token's when Pilot holds the same one; otherwise the
    lower of the two on this module's ladder, where a role neither listed nor
    read-only grants nothing. Without `module_role` (an older Pilot), only
    the global demotion applies.
    """
    clamped = dict(payload)
    if payload.get("role") == "admin" and status["role"] != "admin":
        clamped["role"] = status["role"]
    if status["module_role"] is None:
        return clamped, _effective_module_role(clamped)
    granted = _effective_module_role(payload)
    current = _effective_module_role({
        "role": status["role"],
        "permissions": {MODULE_NAME: status["module_role"]} if status["module_role"] else {},
    })
    if current == granted:
        return clamped, granted
    module_role = min(granted, current, key=_role_rank)
    return clamped, module_role if _role_rank(module_role) > -1 else ""


# ── Role in a sibling module ─────────────────────────────────────
# A module session carries this module's role only: Pilot mints just that
# entry of the permissions map. A route that fetches another module's data on
# the caller's behalf, with the service token (which that module trusts
# without any ACL), must first learn the caller's role THERE — from Pilot.
#
# Fail-CLOSED, unlike the revocation check above: the question is whether to
# disclose another module's data, and no answer means no.
_sibling_cache: dict[tuple[str, str], tuple[float, str]] = {}


async def sibling_module_role(user: Optional[User], module: str) -> str:
    """`user`'s current role in `module`, another module of the suite; "" for none.

    - auth disabled (`user is None`): "admin", as everywhere else;
    - pilot mode: Pilot's current answer — the per-module role, else the
      global role mapped as in `_get_module_role` (admin, viewer). An
      inactive account, an unreachable Pilot or a Pilot that does not answer
      `module_role` yields "", and so does a role outside `module`'s ladder;
    - standalone: there is no suite directory to ask; only this module's
      admin, who runs the deployment, is taken as admin there too.
    """
    if user is None:
        return "admin"
    if AUTH_MODE != "pilot":
        return "admin" if getattr(user, "role", "") == "admin" else ""
    email = (getattr(user, "email", "") or "").strip().lower()
    if not _revocation_check_enabled() or not email or not module:
        return ""

    import time

    now = time.time()
    hit = _sibling_cache.get((email, module))
    if hit and now - hit[0] < _REVOCATION_TTL:
        return hit[1]

    import httpx

    try:
        async with httpx.AsyncClient(timeout=3.0, follow_redirects=False) as client:
            resp = await client.get(
                f"{_PILOT_URL.rstrip('/')}/api/internal/users/status",
                params={"email": email, "module": module},
                headers={"X-Service-Token": _SERVICE_TOKEN},
            )
        if resp.status_code != 200:
            return ""
        data = resp.json()
    except Exception:
        return ""
    module_role = data.get("module_role")
    if not isinstance(module_role, str):
        return ""
    role = str(data.get("role") or "")
    if not data.get("active"):
        granted = ""
    elif role == "admin":
        granted = "admin"
    else:
        granted = module_role or ("viewer" if role == "viewer" else "")
    if granted not in MODULE_ROLES.get(module, ()):
        granted = ""   # a role outside that module's ladder grants nothing
    _sibling_cache[(email, module)] = (now, granted)
    return granted


# ── User sync ────────────────────────────────────────────────────

async def _sync_user_from_jwt(db: AsyncSession, payload: dict) -> User:
    """Find or create a local user record from JWT claims.

    The JWT is the source of truth for the display name AND the global role
    (Pilot puts both in the payload). If either is present and differs from
    the stored value, refresh it — otherwise the row is frozen at the value
    it was first created with, so a role change in Pilot (or a standalone
    re-login) would never take effect and a demotion would never apply.
    """
    email = payload.get("email", "")
    jwt_name = (payload.get("name") or "").strip()
    jwt_role = payload.get("role")
    fallback_name = email.split("@")[0] if email else ""
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user:
        dirty = False
        if jwt_name and user.name != jwt_name:
            user.name = jwt_name
            dirty = True
        if jwt_role and user.role != jwt_role:
            user.role = jwt_role
            dirty = True
        if dirty:
            await db.commit()
        return user
    user = User(
        email=email,
        name=jwt_name or fallback_name,
        provider="pilot" if AUTH_MODE == "pilot" else "token",
        provider_id=payload.get("sub", ""),
        role=payload.get("role", "user"),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


# ── Standalone accounts ──────────────────────────────────────────
#
# Without Pilot, the module's `users` table is the source of truth for who
# may come in and with which role. The session cookie only proves who the
# caller is: the role is read from the table on every request, so an admin's
# change — a promotion, a demotion, a disabled account — applies to the very
# next request, and a session never recreates an account nor restores a role.

# Each module's roles, lowest to highest — the ones Pilot's user screen offers
# for that module (`_MODULE_ROLES` in Pilot_app.ts; a suite contract keeps the
# two tables equal). A standalone admin grants one of these.
MODULE_ROLES: dict[str, tuple[str, ...]] = {
    "risk": ("viewer", "editor", "admin"),
    "vendor": ("viewer", "manager", "control", "admin"),
    "compliance": ("viewer", "editor", "admin"),
    "audit": ("viewer", "editor", "admin"),
    "asset": ("viewer", "contributor", "admin"),
    "access": ("viewer", "manager", "control", "admin"),
    "surface": ("viewer", "triager", "admin"),
    "appsec": ("viewer", "triager", "admin"),
    "watch": ("viewer", "editor", "admin"),
}
# An account that awaits an admin's approval, and one an admin turned off.
# Any other value outside the ladder (the former "user") counts as pending.
ROLE_PENDING = "pending"
ROLE_DISABLED = "disabled"
# The identity providers a standalone module can sign accounts in with — as
# opposed to the shared deployment token ("token").
IDENTITY_PROVIDERS = ("entra", "google", "oidc")


def module_ladder() -> tuple[str, ...]:
    """The roles a standalone admin can grant in this module."""
    return MODULE_ROLES.get(MODULE_NAME, ("admin",))


def account_state(role: str | None) -> str:
    """``active``, ``pending`` or ``disabled`` for a stored role."""
    if role == ROLE_DISABLED:
        return "disabled"
    return "active" if role in module_ladder() else "pending"


_PENDING_DETAIL = "Account created and awaiting administrator approval"
_DISABLED_DETAIL = "Account disabled"


async def _standalone_user(db: AsyncSession, payload: dict) -> User:
    """The account a standalone session belongs to, as stored now. 401 when
    it no longer exists, is disabled or awaits approval: the session ends."""
    email = payload.get("email", "")
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None or str(user.id) != str(payload.get("sub", "")):
        raise HTTPException(status_code=401, detail="Account no longer exists. Sign in again.")
    state = account_state(user.role)
    if state != "active":
        raise HTTPException(status_code=401,
                            detail=_DISABLED_DETAIL if state == "disabled" else _PENDING_DETAIL)
    return user


async def standalone_sign_in(db: AsyncSession, email: str, *, name: str = "", picture: str = "",
                             provider: str, provider_id: str = "") -> User:
    """Find or create a standalone account at sign-in, and let it in only if
    an admin granted it a role.

    The first account of the module is its admin; every other one is created
    awaiting approval. Raises 403 for an account that awaits approval or was
    disabled — the caller issues a session right after, so refusing here is
    what keeps it shut."""
    email = (email or "").strip().lower()
    await _serialize_account_creation(db)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if user is None:
        first = (await db.execute(select(func.count()).select_from(User))).scalar() == 0
        user = User(email=email, name=name or email.split("@")[0], picture=picture or None,
                    provider=provider, provider_id=provider_id or "",
                    role="admin" if first else ROLE_PENDING, last_login=now)
        db.add(user)
    else:
        if name:
            user.name = name
        if picture:
            user.picture = picture
        if provider in IDENTITY_PROVIDERS:
            # Signed in through an identity provider: the account is that
            # provider's from now on, even if it was first created with the
            # shared token (what closes the token, see the module's auth).
            user.provider, user.provider_id = provider, provider_id or user.provider_id
        user.last_login = now
    await db.commit()
    await db.refresh(user)
    state = account_state(user.role)
    if state != "active":
        raise HTTPException(status_code=403,
                            detail=_DISABLED_DETAIL if state == "disabled" else _PENDING_DETAIL)
    return user


async def _serialize_account_creation(db: AsyncSession) -> None:
    """Two first sign-ins at the same time must not both create an admin:
    on PostgreSQL, hold a transaction-wide lock while the module decides.
    (SQLite, used by the unit tests, serialises writes by itself.)"""
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtext('ciso-standalone-accounts'))"))


async def local_account(db: AsyncSession) -> User | None:
    """The module's local account: the one its key (AUTH_TOKEN) opens — the
    oldest admin created with the key, never by an identity provider. Any
    other account created with the key is an ordinary account."""
    return (await db.execute(select(User).where(User.provider == "token", User.role == "admin")
                             .order_by(User.created_at, User.id))).scalars().first()


def is_local_account(user: User, local: User | None) -> bool:
    return local is not None and user.id == local.id


async def standalone_local_sign_in(db: AsyncSession, email: str) -> User:
    """Sign in with the module's key: always the same local account, the
    module's admin. The address only names it when it is created (it is not
    bound by the allowed email domains); afterwards the key opens that
    account whatever address is typed. Raises 409 when the address belongs
    to another account — the key never takes one over, nor brings back a
    disabled or pending one."""
    now = datetime.now(timezone.utc)
    await _serialize_account_creation(db)
    user = await local_account(db)
    if user is None:
        email = (email or "").strip().lower() or "admin@local"
        if (await db.execute(select(User).where(User.email == email))).scalar_one_or_none() is not None:
            raise HTTPException(status_code=409, detail=(
                "This address belongs to another account: name the local account with another address"))
        user = User(email=email, name=email.split("@")[0], provider="token", provider_id="token",
                    role="admin")  # the key's account is the module's admin
        db.add(user)
    user.last_login = now
    await db.commit()
    await db.refresh(user)
    return user


def standalone_permissions(user: User) -> dict:
    """The `permissions` claim of a standalone session: this module only."""
    return {MODULE_NAME: user.role} if MODULE_NAME else {}


# ── Module-role resolution ───────────────────────────────────────

def _get_module_role(payload: dict) -> str:
    """Extract the role for this module from the JWT permissions dict.

    A per-module role always wins. Otherwise a global role maps through:
    a suite admin is admin everywhere, and a suite "viewer" is read-only
    everywhere (instead of being blocked at get_current_user with no role)."""
    perms = payload.get("permissions") or {}
    if MODULE_NAME and MODULE_NAME in perms:
        return perms[MODULE_NAME]
    role = payload.get("role")
    if role == "admin":
        return "admin"
    if role == "viewer":
        return "viewer"
    return ""


def _effective_module_role(payload: dict) -> str:
    """`_get_module_role`, with a suite admin admin here whatever the map says
    — even a lower right on this module, which a suite role may well give."""
    if payload.get("role") == "admin":
        return "admin"
    return _get_module_role(payload)


async def _resolve_user_from_cookie(
    request: Request,
    db: AsyncSession,
) -> tuple[Optional[User], str]:
    """Decode the JWT cookie, sync the user row and return (user, module_role).
    Raises 401 if unauthenticated, but does NOT check module permissions
    — callers decide what to enforce."""
    if not auth_enabled():
        return None, "admin"
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = decode_jwt(token)
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    if AUTH_MODE != "pilot":
        user = await _standalone_user(db, payload)
        user._module_role = user.role  # type: ignore
        return user, user.role
    module_role = _effective_module_role(payload)
    status = await _upstream_status(payload.get("email", ""), float(payload.get("exp") or 0))
    if status is not None:
        if not status["active"]:
            raise HTTPException(
                status_code=401,
                detail="Account no longer active. Sign in again.",
            )
        payload, module_role = _clamp_to_upstream(payload, status)
    user = await _sync_user_from_jwt(db, payload)
    user._module_role = module_role or ""  # type: ignore
    return user, module_role or ""


# ── FastAPI dependencies ─────────────────────────────────────────

async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """Standard dependency for business routes — rejects users without
    a module role with 403.

    Returns `None` **only** when `auth_enabled()` is False (AUTH_MODE=none):
    the caller is admin and there is no identity to attribute anything to.
    An unauthenticated caller never gets here — this raises 401 first. Do
    not re-interpret the `None`; see "THE `None` CONTRACT" above.
    """
    user, module_role = await _resolve_user_from_cookie(request, db)
    if user is not None and not module_role:
        raise HTTPException(status_code=403, detail="No access to this module")
    return user


async def get_current_user_permissive(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """Permissive dependency for /auth/me and /auth/role — always returns
    the user regardless of module permissions.

    Same `None` contract as `get_current_user`: `None` = auth disabled,
    not anonymous.
    """
    user, _ = await _resolve_user_from_cookie(request, db)
    return user


def require_identity(user: Optional[User]) -> User:
    """Narrow the sentinel to a real user, or refuse the request explicitly.

    For the few endpoints whose data model is keyed on *who* you are — a
    NOT NULL `user_id` foreign key (per-user alert triage), or an object
    that must be created with a real owner (a Watch scope, whose `owner_id`
    only becomes NULL when that account is deleted). With auth disabled
    there is no identity to key the row
    on and no row can be written, so answer 503 with the actual cause
    rather than letting `user.id` raise AttributeError -> 500.

    Use this ONLY when an identity is structurally required. For plain
    ownership stamping prefer `user.id if user else None`, which leaves
    the object unowned in AUTH_MODE=none — the accepted trade-off.
    """
    if user is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "This endpoint records a per-user row and cannot be served "
                "while authentication is disabled (AUTH_MODE=none)."
            ),
        )
    return user


# ── Role helpers ─────────────────────────────────────────────────

def get_module_role(user: Optional[User]) -> str:
    """Module role of `user`, or "admin" when auth is disabled (`user is
    None`). Safe to call with the sentinel — that is the point."""
    if user is None:
        return "admin"  # no auth = full access
    # A real user with no role for THIS module has no role — not admin.
    # Business routes never reach this branch (get_current_user 403s on an
    # empty module role first), but the permissive dependencies do, and
    # GET /auth/role was answering "admin" for a role-less account.
    return getattr(user, "_module_role", "") or ""


# Canonical module-role vocabulary for the owner-model modules. Centralised so
# the role strings live in ONE place (a typo can't silently create a role that
# maps to nothing) and the ladder below reads as intent. "control" = internal
# controls team, admin-equivalent at the module level.
ADMIN_MODULE_ROLES = ("admin", "control")
EDITOR_MODULE_ROLES = ("editor", "contributor", "manager")
VIEWER_MODULE_ROLES = ("viewer", "reader", "triager")


# Canonical module-role → permission ladder. Single source of truth for the
# owner-model modules (risk, vendor, compliance) so a given role grants the
# SAME rights everywhere instead of each module rolling its own ladder (or, as
# risk did, having none). An unknown/empty role grants nothing.
def perms_for_module_role(role: str) -> list[str]:
    if role in ADMIN_MODULE_ROLES:
        return ["read", "edit", "delete", "share"]
    if role in EDITOR_MODULE_ROLES:
        return ["read", "edit"]
    if role in VIEWER_MODULE_ROLES:
        return ["read"]
    return []


def require_min_role(user: Optional[User], min_role: str, hierarchy: list[str]) -> None:
    """Check the user has at least min_role in the given hierarchy."""
    role = get_module_role(user)
    if role == "admin":
        return
    if not role:
        raise HTTPException(status_code=403, detail="No access to this module")
    if role not in hierarchy or min_role not in hierarchy:
        raise HTTPException(status_code=403, detail=f"Requires {min_role} role")
    if hierarchy.index(role) < hierarchy.index(min_role):
        raise HTTPException(status_code=403, detail=f"Requires {min_role} role, you have {role}")


def require_edit_role(user: Optional[User]) -> None:
    """Gate for creating a business object from scratch (new, import,
    duplicate): the module role must grant `edit` on the shared ladder.
    A read-only role (viewer, reader, triager) would otherwise become owner,
    with full rights, of whatever it creates. `user is None` passes."""
    if user is None or user.role == "admin":
        return
    if "edit" not in perms_for_module_role(get_module_role(user)):
        raise HTTPException(status_code=403, detail="Requires a role that can edit")


def require_admin(user: Optional[User]) -> None:
    """Admin gate. `user is None` = auth disabled = admin: pass through.

    Strictly `admin`: this gate gives the module's administration — accounts,
    connector secrets, AI keys — so the admin-equivalent `control` of the
    permission ladder does NOT pass here. A feature that means "administers
    the business objects" checks `ADMIN_MODULE_ROLES` itself.
    """
    if user is None:
        return
    role = get_module_role(user)
    if role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
