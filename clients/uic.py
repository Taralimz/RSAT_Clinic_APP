"""Generate and check UICs.

Format: first-name letter + surname letter + DD + MM + 2-digit Buddhist year.
On a collision between different people, the surname letter moves along the real
surname. So one person can have several candidate UICs, and a matching UIC never
proves two records are the same person: staff must confirm that.

Clients with no usable name or birth date, or with no letters left, get a separate
random code that contains no personal data.
"""
import calendar
import re
import secrets

BUDDHIST_YEAR_OFFSET = 543
LEAP_YEAR = 2000
UIC_PATTERN = re.compile(r"^[ก-ฮA-Z]{2}(\d{2})(\d{2})\d{2}$")
SEPARATE_CODE_PREFIX = "R-"
SEPARATE_CODE_LENGTH = 8
# Leaves out characters that are easy to misread: 0, O, 1, I, L, U.
SEPARATE_CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
SEPARATE_CODE_PATTERN = re.compile(
    rf"^{SEPARATE_CODE_PREFIX}[{SEPARATE_CODE_ALPHABET}]{{{SEPARATE_CODE_LENGTH}}}$"
)


def name_letters(name):
    """Thai consonants, or Latin letters when the name has no Thai consonants.

    Vowels and tone marks are skipped in Thai, including leading vowels like เ.
    """
    thai = re.findall(r"[ก-ฮ]", name)
    return thai or re.findall(r"[A-Z]", name.upper())


def _date_part(birth_date):
    buddhist_year = birth_date.year + BUDDHIST_YEAR_OFFSET
    return f"{birth_date.day:02d}{birth_date.month:02d}{buddhist_year % 100:02d}"


def candidate_uics(first_name, last_name, birth_date):
    """All UICs this person could hold, in order. Empty if details are missing."""
    first_letters = name_letters(first_name)
    surname_letters = list(dict.fromkeys(name_letters(last_name)))
    if not first_letters or not surname_letters or birth_date is None:
        return []
    date_part = _date_part(birth_date)
    return [f"{first_letters[0]}{letter}{date_part}" for letter in surname_letters]


def first_available_uic(candidates, taken):
    """First candidate not in taken, or None when a separate code is needed."""
    return next((uic for uic in candidates if uic not in taken), None)


def generate_separate_code():
    body = "".join(
        secrets.choice(SEPARATE_CODE_ALPHABET) for _ in range(SEPARATE_CODE_LENGTH)
    )
    return f"{SEPARATE_CODE_PREFIX}{body}"


def is_valid_uic(uic):
    if SEPARATE_CODE_PATTERN.match(uic):
        return True
    match = UIC_PATTERN.match(uic)
    if not match:
        return False
    day, month = int(match[1]), int(match[2])
    if not 1 <= month <= 12:
        return False
    return 1 <= day <= calendar.monthrange(LEAP_YEAR, month)[1]
