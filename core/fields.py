from django.core.exceptions import FieldError
from django.db import models

from core import crypto


class Sealed:
    """An encrypted value loaded from the database. Printing it reveals nothing."""

    __slots__ = ("token",)

    def __init__(self, token):
        self.token = token

    def __repr__(self):
        return "<sealed>"

    def __eq__(self, other):
        return isinstance(other, Sealed) and self.token == other.token

    def __hash__(self):
        return hash(self.token)

    def reveal(self):
        """Only clients.services.reveal_pii may call this, because it writes the audit."""
        return crypto.decrypt(self.token)


class EncryptedTextField(models.TextField):
    """Encrypts on write and stays sealed on read. Empty values are stored as NULL."""

    def from_db_value(self, value, expression, connection):
        return None if value is None else Sealed(value)

    def get_prep_value(self, value):
        if isinstance(value, Sealed):
            return value.token
        if value is None or value == "":
            return None
        return crypto.encrypt(str(value))

    def get_lookup(self, lookup_name):
        if lookup_name != "isnull":
            raise FieldError("Encrypted fields cannot be searched; use a keyed hash")
        return super().get_lookup(lookup_name)
