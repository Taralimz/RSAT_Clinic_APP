// Registration form rules staff can fix before sending. The server checks everything again.

export const EMPTY = {
  first_name: "", last_name: "", nickname: "", birth_day: "", birth_month: "", birth_year_be: "",
  national_id: "", phone: "", line_id: "", address: "", sex_at_birth: "", gender_identity: "", nationality: "",
};
export type Form = typeof EMPTY;
export type Errors = Partial<Record<keyof Form, string[]>>;

export const MONTHS = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"];
export const THIS_YEAR_BE = new Date().getFullYear() + 543;

export function check(form: Form): Errors {
  const errors: Errors = {};
  const day = Number(form.birth_day), month = Number(form.birth_month), year = Number(form.birth_year_be);
  if (form.birth_year_be && (!Number.isInteger(year) || year < 2400 || year > THIS_YEAR_BE)) {
    errors.birth_year_be = [`ใส่ปี พ.ศ. 4 หลัก ระหว่าง 2400 ถึง ${THIS_YEAR_BE}`];
  }
  if (form.birth_day && (!Number.isInteger(day) || day < 1 || day > 31)) errors.birth_day = ["วันที่ 1–31"];
  const someDate = form.birth_day || form.birth_month || form.birth_year_be;
  const allDate = form.birth_day && form.birth_month && form.birth_year_be;
  if (someDate && !allDate) errors.birth_year_be = [...(errors.birth_year_be ?? []), "กรอกวัน เดือน และปีเกิดให้ครบ หรือเว้นว่างทั้งหมด"];
  if (allDate && !errors.birth_day && !errors.birth_year_be) {
    const d = new Date(year - 543, month - 1, day);
    if (d.getDate() !== day) errors.birth_day = ["วันที่นี้ไม่มีในเดือนที่เลือก"];
    else if (d > new Date()) errors.birth_year_be = ["วันเกิดต้องไม่เกินวันนี้"];
  }
  const id = form.national_id.replace(/\D/g, "");
  if (form.national_id && id.length !== 13) errors.national_id = ["เลขบัตรประชาชนต้องมี 13 หลัก"];
  if (form.phone && !/^[0-9+\-\s]{9,15}$/.test(form.phone)) errors.phone = ["เบอร์โทรไม่ถูกต้อง"];
  if (!form.sex_at_birth) errors.sex_at_birth = ["เลือกเพศกำเนิด"];
  if (!form.gender_identity) errors.gender_identity = ["เลือกอัตลักษณ์ทางเพศ"];
  return errors;
}
