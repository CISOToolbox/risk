# -----------------------------------------------------------------------------
# Generated file - do not edit.
# It is overwritten at every release; a change made here is lost.
# See CONTRIBUTING.md.
# -----------------------------------------------------------------------------
"""Local personnel directory — standalone fallback for the user picker.

When a module runs WITHOUT Pilot (standalone), `directory_source == 'local'`
and there is no central directory. This file gives each module its own local
personnel base, stored as a JSON list in `app_settings` (key DIRECTORY_KEY) so
**no dedicated table / Alembic migration** is needed.

Copied verbatim into each module's ``src/directory_common.py`` (same manual
mechanism as ``connectors_common.py`` / ``auth_common.py``). The directory route
(``routes/directory_proxy.py``) calls these helpers when the effective source is
'local'; in 'pilot' mode it keeps proxying to Pilot's central directory.

Shape of a person: {id, email, prenom, nom, fonction}. `email` is the identity.
"""
from __future__ import annotations

import json
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import AppSettings

DIRECTORY_KEY = "directory_personnel"


async def _load(db: AsyncSession) -> list[dict]:
    return await _load_key(db, DIRECTORY_KEY)


async def _save(db: AsyncSession, people: list[dict]) -> None:
    await _save_key(db, DIRECTORY_KEY, people)


async def list_local_personnel(db: AsyncSession) -> list[dict]:
    """Return the local personnel list (empty if none)."""
    return await _load(db)


async def create_local_personnel(db: AsyncSession, body: dict) -> tuple[int, dict]:
    """Create a local person. Returns (status, payload).

    - 400 on invalid input (missing email/name)
    - 409 with the EXISTING person when the email is already present
    - 201 with the created person otherwise
    """
    email = (body.get("email") or "").strip()
    nom = (body.get("nom") or "").strip()
    prenom = (body.get("prenom") or "").strip()
    fonction = (body.get("fonction") or "").strip()
    if not email or "@" not in email:
        return 400, {"detail": "A valid email is required"}
    if not nom and not prenom:
        return 400, {"detail": "A last name or first name is required"}

    people = await _load(db)
    for p in people:
        if (p.get("email") or "").lower() == email.lower():
            return 409, p  # duplicate — return existing so the caller can reuse it

    person = {
        "id": uuid.uuid4().hex[:12],
        "email": email,
        "prenom": prenom,
        "nom": nom,
        "fonction": fonction,
    }
    people.append(person)
    await _save(db, people)
    return 201, person


# ── Local functions (FEAT-76) ─────────────────────────────────────
# A function ("CISO") held by people of the local directory, stored like the
# people: a JSON list in app_settings. Shape {id, nom, description, members}.
FUNCTIONS_KEY = "directory_functions"


async def _load_key(db: AsyncSession, key: str) -> list[dict]:
    res = await db.execute(select(AppSettings).where(AppSettings.key == key))
    row = res.scalar_one_or_none()
    if not row or not row.value:
        return []
    try:
        data = json.loads(row.value)
        return data if isinstance(data, list) else []
    except (ValueError, TypeError):
        return []


async def _save_key(db: AsyncSession, key: str, items: list[dict]) -> None:
    res = await db.execute(select(AppSettings).where(AppSettings.key == key))
    row = res.scalar_one_or_none()
    payload = json.dumps(items, ensure_ascii=False)
    if row:
        row.value = payload
    else:
        db.add(AppSettings(key=key, value=payload))
    await db.commit()


async def list_local_functions(db: AsyncSession) -> list[dict]:
    """The local functions, by name."""
    return sorted(await _load_key(db, FUNCTIONS_KEY), key=lambda f: str(f.get("nom") or "").lower())


async def save_local_function(db: AsyncSession, body: dict, function_id: str | None = None) -> tuple[int, dict]:
    """Create (no id) or update a local function. Returns (status, payload):
    400 on an invalid input, 404 for an unknown id, 409 on a name taken."""
    functions = await _load_key(db, FUNCTIONS_KEY)
    current = next((f for f in functions if f.get("id") == function_id), None) if function_id else None
    if function_id and current is None:
        return 404, {"detail": "Function not found"}
    fn = dict(current or {"id": uuid.uuid4().hex[:12], "nom": "", "description": "", "members": []})
    if "nom" in body or current is None:
        fn["nom"] = " ".join(str(body.get("nom") or "").split())[:255]
        if not fn["nom"]:
            return 400, {"detail": "A function needs a name"}
    if any(f.get("id") != fn["id"] and str(f.get("nom") or "").lower() == fn["nom"].lower() for f in functions):
        return 409, {"detail": "A function with this name already exists"}
    if "description" in body:
        fn["description"] = str(body.get("description") or "").strip()
    if "members" in body:
        if not isinstance(body["members"], list):
            return 400, {"detail": "members must be a list of person ids"}
        known = {str(p.get("id")) for p in await _load(db)}
        members = sorted({str(m) for m in body["members"]})
        unknown = [m for m in members if m not in known]
        if unknown:
            return 400, {"detail": f"Unknown person: {unknown[0]}"}
        fn["members"] = members
    functions = [f for f in functions if f.get("id") != fn["id"]] + [fn]
    await _save_key(db, FUNCTIONS_KEY, functions)
    return (200 if current else 201), fn


async def delete_local_function(db: AsyncSession, function_id: str) -> bool:
    functions = await _load_key(db, FUNCTIONS_KEY)
    kept = [f for f in functions if f.get("id") != function_id]
    if len(kept) == len(functions):
        return False
    await _save_key(db, FUNCTIONS_KEY, kept)
    return True


# ── Older owner values become references (FEAT-76) ────────────────

async def convert_to_refs(db: AsyncSession, directory, targets: list[tuple], commit: bool = True) -> int:
    """Turn the older values of owner / responsible columns (an email, a
    "First Last" label, a function's name) into references, when they
    designate one person or function of ``directory``. ``targets`` lists
    ``(Model, "column")``. Idempotent; returns the number of values changed."""
    changed = 0
    for model, column in targets:
        col = getattr(model, column)
        rows = (await db.execute(select(model).where(col.isnot(None), col != "",
                                                     ~col.startswith("pp:"), ~col.startswith("fn:")))).scalars().all()
        for row in rows:
            ref = directory.to_ref(getattr(row, column))
            if ref != getattr(row, column):
                setattr(row, column, ref)
                changed += 1
    if changed and commit:
        await db.commit()
    return changed


async def has_refs(db: AsyncSession, targets: list[tuple] | None = None) -> bool:
    """Whether any owner / responsible column holds a reference."""
    for model, column in (REF_TARGETS if targets is None else targets):
        col = getattr(model, column)
        if (await db.execute(select(model).where(col.startswith("pp:") | col.startswith("fn:")).limit(1))).first():
            return True
    return False


# The owner / responsible columns of this module, registered at startup by
# run_ref_conversion: a change of directory source carries them over.
REF_TARGETS: list[tuple] = []


async def rebase_refs(db: AsyncSession, old, new, targets: list[tuple] | None = None) -> int:
    """After the directory source changed (local ↔ Pilot): a reference read
    in the ``old`` directory becomes its readable value (the person's email,
    the function's name), then a reference in the ``new`` one; what the new
    directory does not know keeps that readable value. A reference the old
    directory could not read is left as is. Does not commit."""
    changed = 0
    for model, column in (REF_TARGETS if targets is None else targets):
        col = getattr(model, column)
        rows = (await db.execute(select(model).where(col.startswith("pp:") | col.startswith("fn:")))).scalars().all()
        for row in rows:
            readable = old.export_value(getattr(row, column))
            if not readable:
                continue
            value = new.to_ref(readable)
            if value != getattr(row, column):
                setattr(row, column, value)
                changed += 1
    return changed


async def run_ref_conversion(session_factory, load_directory, targets: list[tuple],
                             attempts: int = 10, delay: float = 30.0, extra=None) -> None:
    """At startup, in the background: wait for a directory (Pilot may start
    after the module), then convert. Gives up quietly after ``attempts``.
    ``extra(db, directory) -> int`` converts what is not a plain column (a
    list of people, say)."""
    import asyncio
    import logging
    log = logging.getLogger("directory-refs")
    REF_TARGETS[:] = targets
    for _ in range(attempts):
        try:
            async with session_factory() as db:
                directory = await load_directory(db)
                if directory.people:
                    n = await convert_to_refs(db, directory, targets)
                    if extra is not None:
                        n += await extra(db, directory)
                    if n:
                        log.info("owner fields: %d older value(s) now reference the directory", n)
                    return
        except Exception as e:                      # a module must start whatever happens here
            log.warning("owner fields conversion failed: %s", e)
        await asyncio.sleep(delay)
