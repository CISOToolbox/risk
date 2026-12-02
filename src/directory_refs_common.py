# -----------------------------------------------------------------------------
# Generated file - do not edit.
# It is overwritten at every release; a change made here is lost.
# See CONTRIBUTING.md.
# -----------------------------------------------------------------------------
"""References to the directory in owner and responsible fields.

An owner or responsible field is a text column. It holds one of:

- ``pp:<id>``: a person of the directory (Pilot's directory, or the module's
  local one when it runs without Pilot);
- ``fn:<id>``: a function of the organisation ("CISO"), held by people of the
  directory;
- an older value: an email, or a "First Last" label, written before the
  references existed or by hand.

A reference survives a change of the person's email or name: the label and
the address are read from the directory each time. ``Directory`` resolves
values; it is pure (no I/O), the caller hands it the people and the
functions it loaded.

Copied verbatim into each module's ``src/directory_refs_common.py``.
"""
from __future__ import annotations

PERSON_PREFIX = "pp:"
FUNCTION_PREFIX = "fn:"

# A person who left or has not arrived yet is not notified.
_NOT_HOLDING = {"inactif", "recrutement"}


class DirectoryUnavailable(Exception):
    """The directory could not be read (Pilot unreachable): a notification
    run waits for the next tick rather than reaching nobody and counting the
    alert as sent."""


def is_ref(value: object) -> bool:
    v = str(value or "")
    return v.startswith(PERSON_PREFIX) or v.startswith(FUNCTION_PREFIX)


def _person_label(p: dict) -> str:
    return (str(p.get("prenom") or "") + " " + str(p.get("nom") or "")).strip()


def _active(p: dict) -> bool:
    return str(p.get("statut") or "").lower() not in _NOT_HOLDING


class Directory:
    """People and functions, indexed for resolution.

    ``people``: ``[{id, email, prenom, nom, statut?}]``.
    ``functions``: ``[{id, nom, members: [person id]}]``.
    """

    def __init__(self, people: list[dict] | None = None, functions: list[dict] | None = None):
        self.people = {str(p.get("id")): p for p in (people or []) if p.get("id")}
        self.functions = {str(f.get("id")): f for f in (functions or []) if f.get("id")}
        self._by_email = {str(p.get("email") or "").strip().lower(): p
                          for p in self.people.values() if p.get("email")}
        by_label: dict[str, list[dict]] = {}
        for p in self.people.values():
            lbl = _person_label(p).lower()
            if lbl:
                by_label.setdefault(lbl, []).append(p)
        # a label two people share designates neither
        self._by_label = {k: v[0] for k, v in by_label.items() if len(v) == 1}
        self._fn_by_name = {str(f.get("nom") or "").strip().lower(): f
                            for f in self.functions.values() if f.get("nom")}

    # ── lookup ──
    def person(self, value: object) -> dict | None:
        v = str(value or "").strip()
        if v.startswith(PERSON_PREFIX):
            return self.people.get(v[len(PERSON_PREFIX):])
        if v and not v.startswith(FUNCTION_PREFIX):
            return self._by_email.get(v.lower()) or self._by_label.get(v.lower())
        return None

    def function(self, value: object) -> dict | None:
        v = str(value or "").strip()
        if v.startswith(FUNCTION_PREFIX):
            return self.functions.get(v[len(FUNCTION_PREFIX):])
        return None

    def holders(self, value: object) -> list[dict]:
        """The people behind a value, active or not: a person, the members of
        a function, nobody for an unknown value."""
        f = self.function(value)
        if f is not None:
            return [self.people[str(m)] for m in (f.get("members") or []) if str(m) in self.people]
        p = self.person(value)
        return [p] if p is not None else []

    # ── what callers use ──
    def label(self, value: object) -> str:
        """The name to show: the person's current name, the function's name,
        "" for a reference that no longer resolves, an older value as is."""
        v = str(value or "").strip()
        if not v:
            return ""
        f = self.function(v)
        if f is not None:
            return str(f.get("nom") or "")
        if is_ref(v):
            p = self.person(v)
            return (_person_label(p) or str(p.get("email") or "")) if p else ""
        return v

    def emails(self, value: object) -> list[str]:
        """The addresses to notify: the person's, or every active holder's of
        the function. An older value that is an email is its own address."""
        v = str(value or "").strip()
        if not v:
            return []
        out: list[str] = []
        holders = self.holders(v)
        if holders:
            out = [str(p.get("email") or "").strip().lower() for p in holders if _active(p) and p.get("email")]
        elif not is_ref(v) and "@" in v:
            out = [v.lower()]
        return sorted(set(out))

    def matches(self, value: object, email: str) -> bool:
        """Whether the person with this email owns / is responsible for it."""
        e = str(email or "").strip().lower()
        return bool(e) and e in self.emails(value)

    def to_ref(self, value: object) -> str:
        """An older value turned into a reference when it designates one
        person of the directory (email in any case, or a label nobody else
        has) or a function (its name, in any case); anything else is
        returned unchanged."""
        v = str(value or "").strip()
        if not v or is_ref(v):
            return v
        p = self.person(v)
        if p is not None:
            return PERSON_PREFIX + str(p.get("id"))
        f = self._fn_by_name.get(v.lower())
        return FUNCTION_PREFIX + str(f.get("id")) if f is not None else v

    def export_value(self, value: object) -> str:
        """A readable value for a CSV export that ``to_ref`` reads back: a
        person's email, a function's name, an older value as stored."""
        v = str(value or "").strip()
        if v.startswith(PERSON_PREFIX):
            p = self.person(v)
            return str((p or {}).get("email") or "") or self.label(v)
        return self.label(v)
