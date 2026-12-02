"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";

import { Alert, Button, Card, Field, PageHeader, inputClass } from "@/components/ui";
import { ApiError, fetcher, post } from "@/lib/api";
import type { ApiErrorBody } from "@/lib/api";
import type { Option } from "@/lib/types";

const EMPTY = {
  first_name: "", last_name: "", nickname: "", birth_day: "", birth_month: "", birth_year_be: "",
  national_id: "", phone: "", line_id: "", address: "", sex_at_birth: "", gender_identity: "", nationality: "",
};
type Form = typeof EMPTY;

export default function NewClientPage() {
  const router = useRouter();
  const [form, setForm] = useState<Form>(EMPTY);
  const [errors, setErrors] = useState<Record<string, string[]>>({});
  const [matches, setMatches] = useState<NonNullable<ApiErrorBody["matches"]>>([]);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const sexes = useSWR<Option[]>("options/?group=sex_at_birth", fetcher).data ?? [];
  const genders = useSWR<Option[]>("options/?group=gender_identity", fetcher).data ?? [];
  const nations = useSWR<Option[]>("options/?group=nationality", fetcher).data ?? [];

  const set = (name: keyof Form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [name]: e.target.value });

  async function submit(extra: object = {}) {
    setBusy(true);
    setProblem("");
    setErrors({});
    try {
      const created = await post<{ id: number }>("clients/", { ...form, ...extra });
      router.push(`/clients/${created.id}`);
    } catch (e) {
      if (!(e instanceof ApiError)) { setProblem("บันทึกไม่สำเร็จ ลองอีกครั้ง"); return; }
      if (e.status === 409 && e.data?.matches) { setMatches(e.data.matches); return; }
      setErrors(e.data?.errors ?? {});
      setProblem(e.data?.detail ?? "บันทึกไม่สำเร็จ");
    } finally {
      setBusy(false);
    }
  }

  const select = (name: keyof Form, label: string, options: Option[], required = true) => (
    <Field label={label} error={errors[name]}>
      <select className={inputClass} value={form[name]} onChange={set(name)} required={required}>
        <option value="">เลือก</option>
        {options.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}
      </select>
    </Field>
  );
  const text = (name: keyof Form, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <Field label={label} error={errors[name]}>
      <input className={inputClass} value={form[name]} onChange={set(name)} {...props} />
    </Field>
  );

  return (
    <>
      <PageHeader
        title="ลงทะเบียนผู้รับบริการ"
        subtitle="ชื่อและวันเกิดไม่บังคับ ถ้าไม่ระบุ ระบบจะออกรหัสแยกให้ ระบบตรวจเคสซ้ำก่อนบันทึกทุกครั้ง"
        back={{ href: "/app/clients", label: "รายชื่อผู้รับบริการ" }}
      />
      {problem && <Alert tone="error">{problem}</Alert>}
      {matches.length > 0 && (
        <Card title="พบเคสที่อาจซ้ำ" className="mb-4 border-amber-300 bg-amber-50/40">
          <p className="mb-3 text-sm text-amber-900">UIC ตรงกันไม่ได้แปลว่าเป็นคนเดียวกัน กรุณาตรวจกับผู้รับบริการก่อนเลือก</p>
          <ul className="mb-4 divide-y divide-amber-200 rounded-xl bg-white ring-1 ring-amber-200">
            {matches.map((m) => (
              <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
                <span><strong>{m.uic}</strong> <span className="text-sm text-slate-500">{m.nickname || "-"} · {m.home_site}</span></span>
                <Button size="sm" variant="secondary" disabled={busy} onClick={() => submit({ same_client: m.id })}>เป็นคนเดียวกัน</Button>
              </li>
            ))}
          </ul>
          <Button disabled={busy} onClick={() => {
            if (window.confirm("ยืนยันว่าเป็นคนละคนกับทุกรายการด้านบน และสร้างเคสใหม่?")) {
              submit({ confirm_distinct: true, distinct: matches.map((m) => m.id) });
            }
          }}>คนละคนทั้งหมด สร้างเคสใหม่</Button>
        </Card>
      )}
      <form onSubmit={(e) => { e.preventDefault(); setMatches([]); submit(); }} autoComplete="off">
        <Card>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {text("first_name", "ชื่อ")}
            {text("last_name", "นามสกุล")}
            {text("nickname", "ชื่อเล่น")}
            <div className="grid grid-cols-3 gap-2">
              {text("birth_day", "วันเกิด", { inputMode: "numeric", placeholder: "วัน" })}
              {text("birth_month", "เดือน", { inputMode: "numeric", placeholder: "เดือน" })}
              {text("birth_year_be", "ปี พ.ศ.", { inputMode: "numeric", placeholder: "2540" })}
            </div>
            {select("sex_at_birth", "เพศกำเนิด", sexes)}
            {select("gender_identity", "อัตลักษณ์ทางเพศ", genders)}
            {select("nationality", "สัญชาติ", nations, false)}
            {text("national_id", "เลขบัตรประชาชน", { inputMode: "numeric" })}
            {text("phone", "เบอร์โทร", { inputMode: "tel" })}
            {text("line_id", "LINE")}
            <div className="sm:col-span-2">
              <Field label="ที่อยู่" error={errors.address}>
                <textarea className={`${inputClass} h-20`} value={form.address} onChange={set("address")} />
              </Field>
            </div>
          </div>
          <p className="mt-4 text-xs text-slate-500">ข้อมูลระบุตัวตนถูกเข้ารหัส และเปิดดูได้เฉพาะผู้มีสิทธิ์พร้อมบันทึกทุกครั้ง</p>
        </Card>
        <div className="mt-4"><Button type="submit" disabled={busy}>ตรวจเคสซ้ำและบันทึก</Button></div>
      </form>
    </>
  );
}
