"""Is this the same doctor? Shared by the sheet import, "Move to KOL Database" and
the one-time move of the advisory boards' old KOL list."""
import re
from typing import Iterable, Optional


def clean(v) -> Optional[str]:
    if v is None:
        return None
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s or None


def phone_key(p: Optional[str]) -> Optional[str]:
    d = re.sub(r"\D", "", p or "")
    return d[-10:] if len(d) >= 7 else None


def name_key(name: Optional[str]) -> str:
    n = re.sub(r"^\s*dr\.?\s*", "", (name or "").lower())
    return re.sub(r"[^a-z]", "", n)


def same_person(a: Optional[str], b: Optional[str]) -> bool:
    """'Dr. G Sneha' and 'Dr Sneha' are one doctor; two doctors who share a clinic
    phone or email ('Dr Krishna Meera' / 'Dr Divya') are not."""
    from difflib import SequenceMatcher
    ka, kb = name_key(a), name_key(b)
    if not ka or not kb:
        return False
    return ka == kb or ka in kb or kb in ka or SequenceMatcher(None, ka, kb).ratio() >= 0.7


class ContactIndex:
    """Finds a doctor among an account's KOL Database records."""

    def __init__(self, contacts: Iterable):
        self.by_email, self.by_phone, self.by_name = {}, {}, {}
        for c in contacts:
            self.add(c)

    def add(self, c):
        if c.email:
            self.by_email.setdefault(c.email.lower(), []).append(c)
        if phone_key(c.phone):
            self.by_phone.setdefault(phone_key(c.phone), []).append(c)
        self.by_name.setdefault(name_key(c.name), []).append(c)

    def find(self, name, email, phone):
        # Same email or phone AND a matching name; with neither, the same name.
        for pool in ((self.by_email.get(email.lower()) if email else None),
                     (self.by_phone.get(phone_key(phone)) if phone else None)):
            for c in pool or []:
                if same_person(c.name, name):
                    return c
        if not email and not phone:
            for c in self.by_name.get(name_key(name), []):
                return c
        return None
