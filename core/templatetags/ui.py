"""Small UI helpers: status badges and navigation links."""
from django import template
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

register = template.Library()

# Status codes across the app, grouped by how they should look. Codes are the
# stored values; the label shown is always the model's own display text.
TONES = {
    "ok": {
        "done", "completed", "attended", "treatment_started", "confirmed", "notified",
        "active", "current",
    },
    "info": {"waiting", "scheduled", "pending", "ordered", "in_progress", "sent", "arrived", "draft"},
    "warn": {"in_service", "reported", "rescheduled", "lost", "not_notified", "setup", "suspended"},
    "danger": {"left", "missed", "refused", "rejected", "cancelled", "positive"},
    "muted": {"superseded", "ended", "closed", "inactive", "retired"},
}
TONE_OF = {code: tone for tone, codes in TONES.items() for code in codes}


@register.filter
def badge(code, label=None):
    """{{ obj.status|badge:obj.get_status_display }} renders a coloured pill."""
    tone = TONE_OF.get(str(code), "muted")
    return format_html('<span class="badge badge-{}">{}</span>', tone, label or code)


@register.simple_tag(takes_context=True)
def navlink(context, url_name, label, *args):
    """A menu link marked as the current page when its URL name matches."""
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    current = match is not None and match.url_name == url_name and (
        not args or [str(a) for a in match.args or match.kwargs.values()] == [str(a) for a in args]
    )
    if current:
        return format_html('<a href="{}" aria-current="page">{}</a>', reverse(url_name, args=args), label)
    return format_html('<a href="{}">{}</a>', reverse(url_name, args=args), label)


THAI_MONTHS = (
    "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
    "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.",
)
BUDDHIST_OFFSET = 543


@register.filter
def thdate(value, style="short"):
    """Thai Buddhist-era dates, as staff write them (D42).

    short: 02/12/2569 · long: 2 ธ.ค. 2569 · datetime: 02/12/2569 14:05
    """
    if not value:
        return ""
    if hasattr(value, "hour"):
        value = timezone.localtime(value) if timezone.is_aware(value) else value
    year = value.year + BUDDHIST_OFFSET
    if style == "long":
        return f"{value.day} {THAI_MONTHS[value.month - 1]} {year}"
    text = f"{value.day:02d}/{value.month:02d}/{year}"
    if style.startswith("datetime") and hasattr(value, "hour"):
        text += f" {value.hour:02d}:{value.minute:02d}"
        if style == "datetime_s":
            text += f":{value.second:02d}"
    return text


@register.filter
def waited(value):
    """How long since a moment, in short Thai: 'ไม่ถึง 1 นาที', '25 นาที', '2 ชม. 5 นาที'."""
    if not value:
        return ""
    minutes = int((timezone.now() - value).total_seconds() // 60)
    if minutes < 1:
        return "ไม่ถึง 1 นาที"
    if minutes < 60:
        return f"{minutes} นาที"
    hours, rest = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} ชม. {rest} นาที" if rest else f"{hours} ชม."
    return f"{hours // 24} วัน"


@register.filter
def long_wait(value, minutes=30):
    """True when a client has waited longer than the given minutes."""
    return bool(value) and (timezone.now() - value).total_seconds() > int(minutes) * 60
