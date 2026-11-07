"""Central configuration pages: dropdown options and the test catalog."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from core.models import ChoiceOption
from core.permissions import Perm, has_permission_at_any_site
from lab.models import TestType
from lab.services import save_test_type


def _require_system_manage():
    if not has_permission_at_any_site(Perm.SYSTEM_MANAGE):
        raise PermissionDenied("Missing permission: system.manage")


@login_required
@require_http_methods(["GET", "POST"])
def option_list(request):
    _require_system_manage()
    if request.method == "POST":
        action = request.POST.get("action")
        label = request.POST.get("label", "").strip()[:100]
        if action == "add":
            group = request.POST.get("group", "")
            code = request.POST.get("code", "").strip()[:50]
            if group not in ChoiceOption.Group.values or not code or not label:
                messages.error(request, "กรอกกลุ่ม รหัส และข้อความให้ครบ")
            else:
                try:
                    with transaction.atomic():
                        ChoiceOption.objects.create(group=group, code=code, label=label)
                except IntegrityError:
                    messages.error(request, "รหัสนี้มีอยู่แล้วในกลุ่มนี้")
        else:
            option = ChoiceOption.objects.filter(pk=request.POST.get("option", "0")).first()
            if option is None:
                raise Http404
            if action == "rename" and label:
                option.label = label
            elif action == "toggle":
                option.is_active = not option.is_active
            option.save()
        return redirect("option_list")
    context = {"options": ChoiceOption.objects.all(), "groups": ChoiceOption.Group.choices}
    return render(request, "settings/options.html", context)


def _window_days(value):
    if not value.isdigit() or not 0 < int(value) <= 365:
        raise ValueError
    return int(value)


@login_required
@require_http_methods(["GET", "POST"])
def test_type_list(request):
    _require_system_manage()
    if request.method == "POST":
        existing = None
        if request.POST.get("test_type"):
            existing = TestType.objects.filter(pk=request.POST["test_type"]).first()
            if existing is None:
                raise Http404
        name = request.POST.get("name", "").strip()
        code = request.POST.get("code", "").strip()[:50]
        try:
            window_days = _window_days(request.POST.get("window_days", ""))
            if not name or (existing is None and not code):
                raise ValueError
            with transaction.atomic():
                save_test_type(
                    code=code,
                    name=name[:200],
                    window_days=window_days,
                    is_active=request.POST.get("is_active") == "on",
                    test_type=existing,
                )
        except ValueError:
            messages.error(request, "กรอกชื่อ รหัส และ Window period 1–365 วัน")
        except IntegrityError:
            messages.error(request, "รหัสนี้มีอยู่แล้ว")
        return redirect("test_type_list")
    return render(request, "settings/test_types.html", {"test_types": TestType.objects.all()})
