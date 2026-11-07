from django import forms

from core.models import Role


class StaffForm(forms.Form):
    username = forms.CharField(label="ชื่อผู้ใช้", max_length=150)
    first_name = forms.CharField(label="ชื่อ", max_length=150, required=False)
    last_name = forms.CharField(label="นามสกุล", max_length=150, required=False)
    license_number = forms.CharField(label="เลขใบอนุญาตประกอบวิชาชีพ", max_length=50, required=False)
    roles = forms.ModelMultipleChoiceField(
        label="บทบาท",
        queryset=Role.objects.order_by("pk"),
        to_field_name="code",
        widget=forms.CheckboxSelectMultiple,
    )


class SiteForm(forms.Form):
    code = forms.CharField(label="รหัสสาขา", max_length=20)
    name = forms.CharField(label="ชื่อสาขา", max_length=200)
    address = forms.CharField(label="ที่อยู่", required=False, widget=forms.Textarea)
    license_number = forms.CharField(label="เลขใบอนุญาตสถานพยาบาล", max_length=50, required=False)
    nhso_code = forms.CharField(label="รหัสหน่วยบริการ สปสช.", max_length=20, required=False)
