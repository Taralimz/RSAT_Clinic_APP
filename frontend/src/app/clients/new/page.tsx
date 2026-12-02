"use client";

import { Lock, UserPlus, Users } from "lucide-react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import useSWR from "swr";

import { useConfirm, useToast } from "@/components/feedback";
import { Alert, Button, Card, Field, PageHeader, inputClass } from "@/components/ui";
import { ApiError, fetcher, post } from "@/lib/api";
import type { ApiErrorBody } from "@/lib/api";
import { EMPTY, MONTHS, THIS_YEAR_BE, check } from "@/lib/registration";
import type { Errors, Form } from "@/lib/registration";
import type { Option } from "@/lib/types";

export default function NewClientPage() {
  const router = useRouter();
  const toast = useToast();
  const confirm = useConfirm();
  const [form, setForm] = useState<Form>(EMPTY);
  const [touched, setTouched] = useState(false);
  const [serverErrors, setServerErrors] = useState<Errors>({});
  const [matches, setMatches] = useState<NonNullable<ApiErrorBody["matches"]>>([]);
  const [busy, setBusy] = useState(false);
  const sexes = useSWR<Option[]>("options/?group=sex_at_birth", fetcher).data ?? [];
  const genders = useSWR<Option[]>("options/?group=gender_identity", fetcher).data ?? [];
  const nations = useSWR<Option[]>("options/?group=nationality", fetcher).data ?? [];

  const localErrors = useMemo(() => check(form), [form]);
  // Server errors are cleared field by field as staff edit, so only keep the ones left.
  const errors: Errors = { ...(touched ? localErrors : {}) };
  for (const [name, list] of Object.entries(serverErrors) as [keyof Form, string[] | undefined][]) {
    if (list?.length) errors[name] = [...(errors[name] ?? []), ...list];
  }
  const age = useMemo(() => {
    const y = Number(form.birth_year_be);
    return y >= 2400 && y <= THIS_YEAR_BE ? THIS_YEAR_BE - y : null;
  }, [form.birth_year_be]);
  const noName = !form.first_name && !form.last_name;

  const set = (name: keyof Form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
    setForm({ ...form, [name]: e.target.value });
    setServerErrors({ ...serverErrors, [name]: undefined });
  };

  async function submit(extra: object = {}) {
    setTouched(true);
    if (Object.keys(localErrors).length) { toast("ตรวจช่องที่มีข้อความสีแดงอีกครั้ง", "error"); return; }
    setBusy(true);
    try {
      const created = await post<{ id: number; uic: string }>("clients/", { ...form, ...extra });
      toast(`ลงทะเบียนแล้ว UIC ${created.uic}`);
      router.push(`/clients/${created.id}`);
    } catch (e) {
      if (!(e instanceof ApiError)) { toast("บันทึกไม่สำเร็จ ลองอีกครั้ง", "error"); return; }
      if (e.status === 409 && e.data?.matches) {
        setMatches(e.data.matches);
        window.scrollTo({ top: 0, behavior: "smooth" });
        return;
      }
      setServerErrors((e.data?.errors ?? {}) as Errors);
      toast(e.data?.detail ?? "บันทึกไม่สำเร็จ", "error");
    } finally {
      setBusy(false);
    }
  }

  const invalid = (name: keyof Form) => (errors[name]?.length ? true : undefined);
  const select = (name: keyof Form, label: string, options: Option[], required: boolean) => (
    <Field label={label} required={required} error={errors[name]}>
      <select className={inputClass} value={form[name]} onChange={set(name)} aria-invalid={invalid(name)}>
        <option value="">เลือก</option>
        {options.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}
      </select>
    </Field>
  );

  return (
    <div className="mx-auto max-w-4xl pb-24">
      <PageHeader title="ลงทะเบียนผู้รับบริการ" back={{ href: "/clients", label: "รายชื่อผู้รับบริการ" }}
        subtitle="ระบบจะตรวจว่าเคยลงทะเบียนแล้วหรือยังก่อนบันทึกทุกครั้ง" />

      {matches.length > 0 && (
        <section className="mb-6 rounded-2xl border-2 border-amber-300 bg-amber-50 p-5">
          <h2 className="flex items-center gap-2 text-lg font-semibold text-amber-900"><Users className="size-5" />พบผู้รับบริการที่อาจเป็นคนเดียวกัน</h2>
          <p className="mt-1 text-sm text-amber-900">UIC ตรงกันไม่ได้แปลว่าเป็นคนเดียวกัน ถามผู้รับบริการให้แน่ใจก่อนเลือก</p>
          <ul className="mt-4 space-y-2">
            {matches.map((m) => (
              <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-white p-3 ring-1 ring-amber-200">
                <div>
                  <p className="font-bold text-slate-900">{m.uic}</p>
                  <p className="text-sm text-slate-500">{m.nickname || "ไม่มีชื่อเล่น"} · สาขาหลัก {m.home_site}</p>
                </div>
                <Button variant="secondary" disabled={busy} onClick={() => submit({ same_client: m.id })}>ใช่ คนนี้</Button>
              </li>
            ))}
          </ul>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button disabled={busy} onClick={async () => {
              const ok = await confirm({ title: "ยืนยันว่าเป็นคนละคน?", body: "ระบบจะสร้างผู้รับบริการใหม่ ถ้าที่จริงเป็นคนเดียวกัน ข้อมูลจะแยกเป็นสองระเบียน", confirm: "คนละคน สร้างใหม่" });
              if (ok) submit({ confirm_distinct: true, distinct: matches.map((m) => m.id) });
            }}>ไม่ใช่ทุกคน สร้างใหม่</Button>
            <Button variant="ghost" onClick={() => setMatches([])}>กลับไปแก้ข้อมูล</Button>
          </div>
        </section>
      )}

      <form onSubmit={(e) => { e.preventDefault(); setMatches([]); submit(); }} autoComplete="off" noValidate className="space-y-4">
        <Card title="1. ชื่อและวันเกิด" icon={<UserPlus className="size-4 text-brand-600" />}>
          <p className="mb-4 text-sm text-slate-500">ใช้สร้าง UIC และตรวจเคสซ้ำ ไม่บังคับ ถ้าผู้รับบริการไม่ประสงค์ระบุ ระบบจะออกรหัสแยกให้</p>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="ชื่อ" error={errors.first_name}><input className={inputClass} value={form.first_name} onChange={set("first_name")} /></Field>
            <Field label="นามสกุล" error={errors.last_name}><input className={inputClass} value={form.last_name} onChange={set("last_name")} /></Field>
            <Field label="ชื่อเล่น" hint="ใช้เรียกในคิว" error={errors.nickname}><input className={inputClass} value={form.nickname} onChange={set("nickname")} /></Field>
          </div>
          <div className="mt-4 grid grid-cols-3 gap-3 sm:max-w-xl">
            <Field label="วันเกิด" error={errors.birth_day}>
              <input className={inputClass} inputMode="numeric" placeholder="วัน" value={form.birth_day} onChange={set("birth_day")} aria-invalid={invalid("birth_day")} />
            </Field>
            <Field label="เดือน" error={errors.birth_month}>
              <select className={inputClass} value={form.birth_month} onChange={set("birth_month")}>
                <option value="">เดือน</option>
                {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
              </select>
            </Field>
            <Field label="ปี พ.ศ." error={errors.birth_year_be} hint={age !== null ? `อายุประมาณ ${age} ปี` : "เช่น 2540"}>
              <input className={inputClass} inputMode="numeric" maxLength={4} placeholder="2540" value={form.birth_year_be} onChange={set("birth_year_be")} aria-invalid={invalid("birth_year_be")} />
            </Field>
          </div>
          {noName && <p className="mt-3 text-xs text-slate-500">ยังไม่ได้กรอกชื่อ ระบบจะออกรหัสแยกแทน UIC</p>}
        </Card>

        <Card title="2. เพศและสัญชาติ">
          <p className="mb-4 text-sm text-slate-500">เพศกำเนิดและอัตลักษณ์ทางเพศเป็นคนละข้อ ถามตามที่ผู้รับบริการต้องการระบุ</p>
          <div className="grid gap-4 sm:grid-cols-3">
            {select("sex_at_birth", "เพศกำเนิด", sexes, true)}
            {select("gender_identity", "อัตลักษณ์ทางเพศ", genders, true)}
            {select("nationality", "สัญชาติ", nations, false)}
          </div>
        </Card>

        <Card title="3. ข้อมูลติดต่อ (ไม่บังคับ)" icon={<Lock className="size-4 text-brand-600" />}>
          <p className="mb-4 text-sm text-slate-500">เข้ารหัสทันทีที่บันทึก เปิดดูได้เฉพาะผู้มีสิทธิ์ และทุกครั้งถูกบันทึก</p>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="เลขบัตรประชาชน" error={errors.national_id}>
              <input className={inputClass} inputMode="numeric" maxLength={17} value={form.national_id} onChange={set("national_id")} aria-invalid={invalid("national_id")} />
            </Field>
            <Field label="เบอร์โทร" error={errors.phone}>
              <input className={inputClass} inputMode="tel" value={form.phone} onChange={set("phone")} aria-invalid={invalid("phone")} />
            </Field>
            <Field label="LINE ID" error={errors.line_id}><input className={inputClass} value={form.line_id} onChange={set("line_id")} /></Field>
            <div className="sm:col-span-3">
              <Field label="ที่อยู่" error={errors.address}>
                <textarea className={`${inputClass} h-20 py-2`} value={form.address} onChange={set("address")} />
              </Field>
            </div>
          </div>
        </Card>

        <div className="fixed inset-x-0 bottom-16 z-20 border-t border-slate-200 bg-white/95 px-4 py-3 backdrop-blur md:bottom-0 md:left-60">
          <div className="mx-auto flex max-w-4xl items-center justify-between gap-3">
            <p className="hidden text-sm text-slate-500 sm:block"><span className="text-rose-600">*</span> จำเป็นต้องกรอก</p>
            <Button type="submit" size="lg" disabled={busy} className="w-full sm:w-auto">{busy ? "กำลังตรวจ…" : "ตรวจเคสซ้ำและบันทึก"}</Button>
          </div>
        </div>
      </form>
      {Object.values(serverErrors).some((list) => list?.length) && <Alert tone="error">ตรวจช่องที่มีข้อความสีแดงอีกครั้ง</Alert>}
    </div>
  );
}
