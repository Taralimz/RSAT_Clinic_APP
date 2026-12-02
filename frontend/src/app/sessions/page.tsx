"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";

import { Alert, Button, Card, Empty, Field, Loading, PageHeader, inputClass } from "@/components/ui";
import { ApiError, fetcher, post } from "@/lib/api";
import { thdate } from "@/lib/format";
import type { Me, Sessions } from "@/lib/types";

export default function SessionsPage() {
  const { data, mutate } = useSWR<Sessions>("sessions/", fetcher);
  const me = useSWR<Me>("me/", fetcher).data;
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function act(path: string, body: object, confirmText?: string) {
    if (confirmText && !window.confirm(confirmText)) return;
    setBusy(true);
    setProblem("");
    try {
      await post(path, body);
      await mutate();
    } catch (e) {
      setProblem(e instanceof ApiError ? e.data?.detail ?? e.message : "บันทึกไม่สำเร็จ");
    } finally {
      setBusy(false);
    }
  }

  if (!data) return <Loading />;
  return (
    <>
      <PageHeader title="รอบบริการวันนี้" subtitle="เปิดรอบทุกวันก่อนเริ่ม Visit และปิดรอบเมื่อจบวัน เปลี่ยนเจ้าหน้าที่ประจำรอบได้ระหว่างวัน" />
      {problem && <Alert tone="error">{problem}</Alert>}
      {data.stale_sessions.length > 0 && (
        <Alert tone="error">
          <strong>ยังไม่ได้ปิดรอบของวันก่อน</strong> ต้องปิดก่อนจึงจะเปิดรอบวันนี้ได้
          <ul className="mt-1 list-disc pl-5">
            {data.stale_sessions.map((s) => <li key={s.id}><Link className="underline" href={`/sessions/${s.id}`}>{s.label} · ตรวจและปิดรอบ</Link></li>)}
          </ul>
        </Alert>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {data.sessions.length === 0 && <Card><Empty>วันนี้ยังไม่ได้เปิดรอบบริการ</Empty></Card>}
          {data.sessions.map((s) => {
            const onIds = new Set(s.staff.map((d) => d.user));
            const others = data.staff_candidates.filter((u) => !onIds.has(u.id));
            return (
              <Card key={s.id} title={`${s.kind === "mobile" ? "Mobile" : "ประจำที่"}${s.location_name ? ` · ${s.location_name}` : ""}`}
                actions={<>
                  <span className="text-sm text-slate-500">เปิด {thdate(s.opened_at, "time")} น.</span>
                  <Link href={`/sessions/${s.id}`} className="inline-flex h-8 items-center rounded-lg px-3 text-sm font-semibold text-rose-700 ring-1 ring-inset ring-rose-300 hover:bg-rose-50">ปิดรอบ</Link>
                </>}>
                <h3 className="mb-2 text-sm font-semibold text-slate-600">เจ้าหน้าที่ประจำรอบ</h3>
                <ul className="mb-3 divide-y divide-slate-100 text-sm">
                  {s.staff.map((d) => (
                    <li key={d.user} className="flex items-center justify-between py-2">
                      <span>{d.username} <span className="text-xs text-slate-500">ตั้งแต่ {thdate(d.started_at, "time")} น.</span></span>
                      <Button size="sm" variant="ghost" disabled={busy}
                        onClick={() => act(`sessions/${s.id}/duty/`, { user: d.user, action: "end" }, `${d.username} ออกจากรอบนี้?`)}>ออกจากรอบ</Button>
                    </li>
                  ))}
                  {s.staff.length === 0 && <li className="py-2 text-slate-500">ยังไม่มีเจ้าหน้าที่ประจำรอบ</li>}
                </ul>
                {others.length > 0 && <AddDuty others={others} busy={busy} onAdd={(user) => act(`sessions/${s.id}/duty/`, { user, action: "add" })} />}
              </Card>
            );
          })}
        </div>
        {data.stale_sessions.length === 0 && (
          <OpenSession data={data} me={me} busy={busy} onOpen={(body) => act("sessions/", body)} />
        )}
      </div>
    </>
  );
}

function AddDuty({ others, busy, onAdd }: { others: Sessions["staff_candidates"]; busy: boolean; onAdd: (user: number) => void }) {
  const [user, setUser] = useState(String(others[0].id));
  return (
    <div className="flex flex-wrap gap-2">
      <label className="sr-only" htmlFor="add-duty">เพิ่มเจ้าหน้าที่</label>
      <select id="add-duty" className={`${inputClass} max-w-xs`} value={user} onChange={(e) => setUser(e.target.value)}>
        {others.map((u) => <option key={u.id} value={u.id}>{u.username}</option>)}
      </select>
      <Button variant="secondary" disabled={busy} onClick={() => onAdd(Number(user))}>+ เพิ่มเข้ารอบ</Button>
    </div>
  );
}

function OpenSession({ data, me, busy, onOpen }: { data: Sessions; me?: Me; busy: boolean; onOpen: (body: object) => void }) {
  const [kind, setKind] = useState(data.kinds[0]?.code ?? "fixed");
  const [place, setPlace] = useState("");
  const [lat, setLat] = useState("");
  const [lng, setLng] = useState("");
  const mine = data.staff_candidates.find((u) => u.username === me?.username)?.id;
  const [staff, setStaff] = useState<number[]>(mine ? [mine] : []);
  const toggle = (id: number) => setStaff(staff.includes(id) ? staff.filter((s) => s !== id) : [...staff, id]);

  return (
    <Card title="เปิดรอบใหม่">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onOpen({ kind, location_name: place, latitude: lat, longitude: lng, staff }); }}>
        <Field label="ประเภท">
          <select className={inputClass} value={kind} onChange={(e) => setKind(e.target.value)}>
            {data.kinds.map((k) => <option key={k.code} value={k.code}>{k.label}</option>)}
          </select>
        </Field>
        <Field label="สถานที่" hint="บังคับสำหรับ Mobile">
          <input className={inputClass} value={place} maxLength={200} onChange={(e) => setPlace(e.target.value)} />
        </Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label="ละติจูด"><input className={inputClass} inputMode="decimal" value={lat} onChange={(e) => setLat(e.target.value)} /></Field>
          <Field label="ลองจิจูด"><input className={inputClass} inputMode="decimal" value={lng} onChange={(e) => setLng(e.target.value)} /></Field>
        </div>
        <fieldset>
          <legend className="mb-1 text-sm font-semibold text-slate-700">เจ้าหน้าที่ประจำรอบ</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {data.staff_candidates.map((u) => (
              <label key={u.id} className="flex items-center gap-1.5 text-sm">
                <input type="checkbox" checked={staff.includes(u.id)} onChange={() => toggle(u.id)} /> {u.username}
              </label>
            ))}
          </div>
        </fieldset>
        <Button type="submit" disabled={busy} className="w-full">เปิดรอบ</Button>
      </form>
    </Card>
  );
}
