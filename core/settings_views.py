"""Central configuration pages: dropdown options and the test catalog."""
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from core.current_site import site_required
from core.models import ChoiceOption, ServiceModule, SiteServiceModule
from core.modules import registered_codes, save_service_module, set_site_module
from core.permissions import FULL, Perm, has_permission_at_any_site, site_levels
from lab.models import Assay, AssayOption, TestKit, TestType
from lab.services import (
    CatalogError,
    add_assay,
    add_assay_option,
    add_kit,
    save_test_type,
    set_interpretation_rule,
    toggle_active,
)
from followup.linkage import alert_days, save_alert_days
from followup.models import AppointmentType, ResultFollowUp
from followup.services import FollowUpError, add_result_follow_up, save_appointment_type
from reports.models import ResultClass
from reports.services import (
    ReportConfigError,
    remove_result_class,
    set_report_group,
    set_result_class,
)
from followup.services import toggle_active as toggle_follow_up
from rules.models import Rule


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


def _decimal_or_none(value):
    value = value.strip()
    if not value:
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        raise CatalogError("ค่าต่ำสุดและสูงสุดต้องเป็นตัวเลข") from None


def _apply_catalog_action(request, test_type):
    action = request.POST.get("action")
    if action == "set_rule":
        set_interpretation_rule(test_type, request.POST.get("rule_code", ""))
    elif action == "add_assay":
        add_assay(
            test_type,
            code=request.POST.get("code", "").strip(),
            name=request.POST.get("name", "").strip()[:200] or "-",
            kind=request.POST.get("kind", ""),
            unit=request.POST.get("unit", "")[:30],
            min_value=_decimal_or_none(request.POST.get("min_value", "")),
            max_value=_decimal_or_none(request.POST.get("max_value", "")),
        )
    elif action in {"add_option", "add_kit", "toggle_assay"}:
        assay = Assay.objects.filter(pk=request.POST.get("assay", "0"), test_type=test_type).first()
        if assay is None:
            raise Http404
        if action == "add_option":
            add_assay_option(
                assay,
                code=request.POST.get("code", "").strip(),
                label=request.POST.get("label", "").strip()[:100] or "-",
            )
        elif action == "add_kit":
            expiry = request.POST.get("expiry_date", "")
            try:
                expiry_date = date.fromisoformat(expiry) if expiry else None
            except ValueError:
                raise CatalogError("วันหมดอายุไม่ถูกต้อง") from None
            add_kit(
                assay,
                brand=request.POST.get("brand", "")[:200],
                lot=request.POST.get("lot", "")[:100],
                expiry_date=expiry_date,
            )
        else:
            toggle_active(assay)
    elif action == "add_follow_up":
        appointment_type = None
        if request.POST.get("appointment_type"):
            appointment_type = AppointmentType.objects.filter(
                pk=request.POST["appointment_type"], is_active=True
            ).first()
            if appointment_type is None:
                raise Http404
        add_result_follow_up(
            test_type,
            result=request.POST.get("result", "").strip(),
            action=request.POST.get("follow_up_action", ""),
            appointment_type=appointment_type,
        )
    elif action == "set_report_group":
        set_report_group(test_type, request.POST.get("report_group", ""))
    elif action == "set_result_class":
        set_result_class(
            test_type,
            result=request.POST.get("result", "").strip(),
            category=request.POST.get("category", ""),
        )
    elif action == "remove_result_class":
        item = ResultClass.objects.filter(
            pk=request.POST.get("result_class", "0"), test_type=test_type
        ).first()
        if item is None:
            raise Http404
        remove_result_class(item)
    elif action == "toggle_follow_up":
        item = ResultFollowUp.objects.filter(
            pk=request.POST.get("follow_up", "0"), test_type=test_type
        ).first()
        if item is None:
            raise Http404
        toggle_follow_up(item)
    elif action == "toggle_option":
        item = AssayOption.objects.filter(
            pk=request.POST.get("option", "0"), assay__test_type=test_type
        ).first()
        if item is None:
            raise Http404
        toggle_active(item)
    elif action == "toggle_kit":
        item = TestKit.objects.filter(
            pk=request.POST.get("kit", "0"), assay__test_type=test_type
        ).first()
        if item is None:
            raise Http404
        toggle_active(item)
    else:
        raise Http404


@login_required
@require_http_methods(["GET", "POST"])
def test_type_detail(request, test_type_id):
    _require_system_manage()
    test_type = TestType.objects.filter(pk=test_type_id).first()
    if test_type is None:
        raise Http404
    if request.method == "POST":
        try:
            with transaction.atomic():
                _apply_catalog_action(request, test_type)
        except (CatalogError, FollowUpError, ReportConfigError) as problem:
            messages.error(request, str(problem))
        return redirect("test_type_detail", test_type_id=test_type.pk)
    context = {
        "test_type": test_type,
        "assays": test_type.assays.prefetch_related("options", "kits"),
        "kinds": Assay.Kind.choices,
        "rules": Rule.objects.filter(category=Rule.Category.INTERPRETATION).order_by("code"),
        "follow_ups": test_type.follow_ups.select_related("appointment_type"),
        "follow_up_actions": ResultFollowUp.Action.choices,
        "appointment_types": AppointmentType.objects.filter(is_active=True),
        "report_groups": ChoiceOption.objects.filter(
            group=ChoiceOption.Group.REPORT_TEST_GROUP, is_active=True
        ),
        "result_classes": test_type.result_classes.all(),
        "result_categories": ResultClass.Category.choices,
    }
    return render(request, "settings/test_type_detail.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def appointment_type_list(request):
    _require_system_manage()
    if request.method == "POST" and request.POST.get("action") == "alert_days":
        try:
            with transaction.atomic():
                save_alert_days(_window_days(request.POST.get("alert_days", "")))
        except (ValueError, FollowUpError):
            messages.error(request, "จำนวนวันต้องอยู่ระหว่าง 1–365")
        return redirect("appointment_type_list")
    if request.method == "POST":
        existing = None
        if request.POST.get("appointment_type"):
            existing = AppointmentType.objects.filter(pk=request.POST["appointment_type"]).first()
            if existing is None:
                raise Http404
        name = request.POST.get("name", "").strip()[:200]
        code = request.POST.get("code", "").strip()[:50]
        try:
            days = _window_days(request.POST.get("default_days", ""))
            if not name or (existing is None and not code):
                raise ValueError
            with transaction.atomic():
                save_appointment_type(
                    code=code,
                    name=name,
                    default_days=days,
                    is_active=request.POST.get("is_active") == "on",
                    appointment_type=existing,
                )
        except ValueError:
            messages.error(request, "กรอกชื่อ รหัส และจำนวนวัน 1–365")
        except IntegrityError:
            messages.error(request, "รหัสนี้มีอยู่แล้ว")
        return redirect("appointment_type_list")
    context = {"appointment_types": AppointmentType.objects.all(), "alert_days": alert_days()}
    return render(request, "settings/appointment_types.html", context)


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


@site_required
@require_http_methods(["GET", "POST"])
def service_module_list(request):
    """Catalog (Super admin) and this site's enabled modules (site settings)."""
    manages_catalog = has_permission_at_any_site(Perm.SYSTEM_MANAGE)
    manages_site = site_levels(Perm.SITE_SETTINGS).get(request.site.pk) == FULL
    if not manages_catalog and not manages_site:
        raise PermissionDenied("Missing permission: site.settings")
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            with transaction.atomic():
                if action == "add":
                    save_service_module(
                        code=request.POST.get("code", "")[:50],
                        name=request.POST.get("name", "")[:200],
                        kind=request.POST.get("kind", ""),
                        sensitivity=request.POST.get("sensitivity", ""),
                    )
                else:
                    module = ServiceModule.objects.filter(
                        pk=request.POST.get("module", "0")
                    ).first()
                    if module is None:
                        raise Http404
                    if action == "toggle_catalog":
                        save_service_module(
                            code=module.code,
                            name=module.name,
                            kind=module.kind,
                            sensitivity=module.sensitivity,
                            is_active=not module.is_active,
                            module=module,
                        )
                    elif action in {"enable", "disable"}:
                        set_site_module(request.site, module, action == "enable")
                    else:
                        raise Http404
        except ValueError:
            messages.error(request, "ข้อมูลไม่ครบหรือไม่ถูกต้อง")
        except IntegrityError:
            messages.error(request, "รหัสนี้มีอยู่แล้ว")
        return redirect("service_module_list")
    enabled = set(
        SiteServiceModule.objects.filter(site=request.site).values_list("module_id", flat=True)
    )
    context = {
        "site": request.site,
        "modules": [
            (module, module.pk in enabled, module.code in registered_codes())
            for module in ServiceModule.objects.all()
        ],
        "manages_catalog": manages_catalog,
        "manages_site": manages_site,
        "kinds": ServiceModule.Kind.choices,
        "sensitivities": ServiceModule.Sensitivity.choices,
    }
    return render(request, "settings/service_modules.html", context)
