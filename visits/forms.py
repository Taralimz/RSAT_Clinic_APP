from django import forms
from django.utils import timezone

from core.models import ChoiceOption
from lab.services import active_test_types


class PretestForm(forms.Form):
    last_risk_date = forms.DateField(
        label="วันที่เสี่ยงล่าสุด (ค.ศ.)",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    kp = forms.ChoiceField(label="กลุ่ม KP")
    tests = forms.ModelMultipleChoiceField(
        label="รายการตรวจ",
        queryset=active_test_types(),
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        options = ChoiceOption.objects.filter(group=ChoiceOption.Group.KP, is_active=True)
        self.fields["kp"].choices = [("", "เลือก")] + [(o.code, o.label) for o in options]
        self.fields["tests"].queryset = active_test_types()

    def clean_last_risk_date(self):
        value = self.cleaned_data["last_risk_date"]
        if value and value > timezone.localdate():
            raise forms.ValidationError("วันที่เสี่ยงล่าสุดต้องไม่เกินวันนี้ (กรอกปี ค.ศ.)")
        return value
