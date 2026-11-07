import re
from datetime import date

from django import forms
from django.utils import timezone

from clients.services import ClientIdentity
from clients.uic import BUDDHIST_YEAR_OFFSET
from core.models import ChoiceOption

EARLIEST_BUDDHIST_YEAR = 2400
BIRTH_FIELDS = ("birth_day", "birth_month", "birth_year_be")


def _options(group):
    options = ChoiceOption.objects.filter(group=group, is_active=True)
    return [("", "เลือก")] + [(option.code, option.label) for option in options]


class ClientRegistrationForm(forms.Form):
    first_name = forms.CharField(label="ชื่อ", max_length=150, required=False)
    last_name = forms.CharField(label="นามสกุล", max_length=150, required=False)
    nickname = forms.CharField(label="ชื่อเล่น", max_length=100, required=False)
    birth_day = forms.IntegerField(label="วันเกิด", required=False, min_value=1, max_value=31)
    birth_month = forms.IntegerField(label="เดือนเกิด", required=False, min_value=1, max_value=12)
    birth_year_be = forms.IntegerField(label="ปีเกิด (พ.ศ.)", required=False)
    national_id = forms.CharField(label="เลขบัตรประชาชน", max_length=20, required=False)
    phone = forms.CharField(label="เบอร์โทร", max_length=20, required=False)
    line_id = forms.CharField(label="LINE", max_length=100, required=False)
    address = forms.CharField(label="ที่อยู่", required=False, widget=forms.Textarea)
    sex_at_birth = forms.ChoiceField(label="เพศกำเนิด")
    gender_identity = forms.ChoiceField(label="อัตลักษณ์ทางเพศ")
    nationality = forms.ChoiceField(label="สัญชาติ", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, group in (
            ("sex_at_birth", ChoiceOption.Group.SEX_AT_BIRTH),
            ("gender_identity", ChoiceOption.Group.GENDER_IDENTITY),
            ("nationality", ChoiceOption.Group.NATIONALITY),
        ):
            self.fields[name].choices = _options(group)

    def clean_national_id(self):
        value = re.sub(r"\D", "", self.cleaned_data["national_id"])
        if value and len(value) != 13:
            raise forms.ValidationError("เลขบัตรประชาชนต้องมี 13 หลัก")
        return value

    def clean(self):
        cleaned = super().clean()
        parts = [cleaned.get(name) for name in BIRTH_FIELDS]
        cleaned["birth_date"] = None
        if any(name in self.errors for name in BIRTH_FIELDS) or not any(parts):
            return cleaned
        if not all(parts):
            raise forms.ValidationError("กรอกวัน เดือน ปีเกิดให้ครบ หรือเว้นว่างทั้งหมด")
        day, month, year_be = parts
        if year_be < EARLIEST_BUDDHIST_YEAR:
            self.add_error("birth_year_be", "กรอกปีเกิดเป็น พ.ศ. เช่น 2543")
            return cleaned
        try:
            birth_date = date(year_be - BUDDHIST_YEAR_OFFSET, month, day)
        except ValueError:
            raise forms.ValidationError("วันเกิดไม่ถูกต้อง") from None
        if birth_date > timezone.localdate():
            self.add_error("birth_year_be", "วันเกิดต้องไม่เกินวันนี้")
            return cleaned
        cleaned["birth_date"] = birth_date
        return cleaned

    def to_identity(self):
        data = self.cleaned_data
        return ClientIdentity(
            first_name=data["first_name"],
            last_name=data["last_name"],
            nickname=data["nickname"],
            national_id=data["national_id"],
            phone=data["phone"],
            line_id=data["line_id"],
            address=data["address"],
            birth_date=data["birth_date"],
            sex_at_birth=data["sex_at_birth"],
            gender_identity=data["gender_identity"],
            nationality=data["nationality"],
        )
