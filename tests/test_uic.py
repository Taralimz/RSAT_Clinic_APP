"""All names and dates here are fictional."""
from datetime import date

import pytest

from clients.uic import (
    candidate_uics,
    first_available_uic,
    generate_separate_code,
    is_valid_uic,
)

BIRTH_DATE = date(2000, 3, 5)  # Buddhist year 2543


def test_uic_uses_first_letters_and_buddhist_date():
    assert candidate_uics("กมล", "รักดี", BIRTH_DATE)[0] == "กร050343"


def test_day_and_month_keep_two_digits():
    assert candidate_uics("กมล", "รักดี", date(2001, 12, 9))[0] == "กร091244"


def test_buddhist_year_rolls_over_century():
    assert candidate_uics("กมล", "รักดี", date(1957, 1, 1))[0] == "กร010100"


def test_next_letter_follows_real_surname_and_skips_vowels():
    assert candidate_uics("กมล", "รับทราบ", BIRTH_DATE) == [
        "กร050343",
        "กบ050343",
        "กท050343",
    ]


def test_different_surnames_with_same_first_letter_collide_then_separate():
    first_person = first_available_uic(candidate_uics("กมล", "รักดี", BIRTH_DATE), set())
    second_person = first_available_uic(
        candidate_uics("กมล", "รับทราบ", BIRTH_DATE), {first_person}
    )
    assert first_person == "กร050343"
    assert second_person == "กบ050343"


def test_keeps_moving_until_uic_is_free():
    candidates = candidate_uics("กมล", "รับทราบ", BIRTH_DATE)
    assert first_available_uic(candidates, {"กร050343", "กบ050343"}) == "กท050343"


def test_no_letters_left_means_separate_code_is_needed():
    candidates = candidate_uics("กมล", "รร", BIRTH_DATE)
    assert candidates == ["กร050343"]
    assert first_available_uic(candidates, {"กร050343"}) is None


@pytest.mark.parametrize(
    "first_name, last_name, expected",
    [
        ("เอก", "ไทยดี", "อท050343"),
        ("ใจดี", "โสภา", "จส050343"),
        (" กมล ", " รักดี ", "กร050343"),
        ("ก้อง", "ร่มเย็น", "กร050343"),
    ],
)
def test_leading_vowels_tone_marks_and_spaces_are_skipped(first_name, last_name, expected):
    assert candidate_uics(first_name, last_name, BIRTH_DATE)[0] == expected


def test_latin_names_use_uppercase_letters():
    assert candidate_uics("alex", "doe", BIRTH_DATE) == [
        "AD050343",
        "AO050343",
        "AE050343",
    ]


@pytest.mark.parametrize(
    "first_name, last_name",
    [("", "รักดี"), ("กมล", ""), ("", ""), ("123", "รักดี"), ("เ", "รักดี")],
)
def test_name_without_letters_gives_no_candidates(first_name, last_name):
    assert candidate_uics(first_name, last_name, BIRTH_DATE) == []


@pytest.mark.parametrize("uic", ["กร050343", "AD050343", "กร290243", "กร311243"])
def test_valid_uic(uic):
    assert is_valid_uic(uic)


@pytest.mark.parametrize(
    "uic",
    [
        "",
        "กร05034",
        "กร0503433",
        "ก1050343",
        "เร050343",
        "กร000343",
        "กร320343",
        "กร051343",
        "กร050043",
        "กร300243",
        "ad050343",
    ],
)
def test_invalid_uic(uic):
    assert not is_valid_uic(uic)


def test_missing_birth_date_gives_no_candidates():
    assert candidate_uics("กมล", "รักดี", None) == []


def test_separate_code_is_valid_and_random():
    codes = {generate_separate_code() for _ in range(50)}
    assert len(codes) == 50
    assert all(is_valid_uic(code) for code in codes)
    assert all(code.startswith("R-") and len(code) == 10 for code in codes)


def test_generated_uics_pass_validation():
    for uic in candidate_uics("เอก", "ไทยดี", date(1996, 2, 29)):
        assert is_valid_uic(uic)
