from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.test import override_settings

from core.models import Site, User
from lab.models import TestType
from rules.models import RuleVersion


@override_settings(DEBUG=False)
def test_demo_data_refuses_without_debug(db):
    with pytest.raises(CommandError):
        call_command("seed_demo")
    assert not Site.objects.filter(code="DEMO").exists()


@override_settings(DEBUG=True)
def test_demo_data_creates_accounts_and_live_fictional_rule_once(db):
    output = StringIO()
    call_command("seed_demo", stdout=output)
    assert User.objects.get(username="demo_mt").must_change_password
    assert TestType.objects.get(code="demo_hiv").interpretation_rule_code
    assert RuleVersion.objects.filter(status=RuleVersion.Status.ACTIVE).count() == 1
    assert "demo_cns" in output.getvalue()
    with pytest.raises(CommandError):
        call_command("seed_demo")
