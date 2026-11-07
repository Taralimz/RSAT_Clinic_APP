import pytest
from cryptography.fernet import Fernet, InvalidToken
from django.test import override_settings

from core import crypto
from core.fields import EncryptedTextField, Sealed


def test_encrypt_round_trip_and_random_output():
    first = crypto.encrypt("ข้อมูลสมมติ")
    assert first != crypto.encrypt("ข้อมูลสมมติ")
    assert crypto.decrypt(first) == "ข้อมูลสมมติ"


def test_rotation_keeps_old_data_readable():
    old_key, new_key = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    with override_settings(PII_ENCRYPTION_KEYS=[old_key]):
        token = crypto.encrypt("ข้อมูลสมมติ")
    with override_settings(PII_ENCRYPTION_KEYS=[new_key, old_key]):
        assert crypto.decrypt(token) == "ข้อมูลสมมติ"


def test_wrong_key_cannot_decrypt():
    token = crypto.encrypt("ข้อมูลสมมติ")
    with override_settings(PII_ENCRYPTION_KEYS=[Fernet.generate_key().decode()]):
        with pytest.raises(InvalidToken):
            crypto.decrypt(token)


def test_keyed_hash_is_stable_and_depends_on_key_and_purpose():
    value = crypto.keyed_hash("a", "1234")
    assert value == crypto.keyed_hash("a", "1234")
    assert value != crypto.keyed_hash("b", "1234")
    with override_settings(PII_HASH_KEY="another-fictional-key"):
        assert value != crypto.keyed_hash("a", "1234")


def test_sealed_value_reveals_nothing_when_printed():
    sealed = Sealed(crypto.encrypt("ข้อมูลสมมติ"))
    assert "ข้อมูลสมมติ" not in f"{sealed} {sealed!r}"
    assert sealed.token not in f"{sealed} {sealed!r}"
    assert sealed.reveal() == "ข้อมูลสมมติ"


def test_empty_value_is_stored_as_null():
    field = EncryptedTextField()
    assert field.get_prep_value("") is None
    assert field.get_prep_value(None) is None
