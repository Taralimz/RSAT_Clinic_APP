"use client";

import { CalendarCheck2, ClipboardList, MapPin, UserMinus, UserPlus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";

import { useConfirm } from "@/components/feedback";
import { Alert, Badge, Button, Card, Empty, Field, LinkButton, Loading, PageHeader, inputClass } from "@/components/ui";
import { fetcher, post } from "@/lib/api";
import { thdate } from "@/lib/format";
import type { Me, Sessions } from "@/lib/types";
import { useAction } from "@/lib/useAction";

export default function SessionsPage() {
  const { data, mutate } = useSWR<Sessions>("sessions/", fetcher);
  const me = useSWR<Me>("me/", fetcher).data;
  const confirm = useConfirm();
  const router = useRouter();
  const { run, busy } = useAction();
  const workAt = (id: number) =>
    run("point", () => post("queue/point/", { point: id }), "").then((ok) => ok !== undefined && router.push("/queue"));
  const act = (key: string, path: string, body: object, done: string) =>
    run(key, () => post(path, body), done).then(() => mutate());

  if (!data) return <Loading />;
  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="รอบบริการวันนี้" subtitle={`${thdate(new Date(), "long")} · เปิดได้หลายจุดพร้อมกัน แต่ละจุดมีคิวและเจ้าหน้าที่ของตัวเอง`} />
      {data.stale_sessions.length > 0 && (
        <Alert tone="error" title="ยังไม่ได้ปิดรอบของวันก่อน"
          action={<LinkButton href={`/sessions/${data.stale_sessions[0].id}`} variant="danger" size="sm">ตรวจและปิดรอบ</LinkButton>}>
          ต้องปิดก่อนจึงจะเปิดรอบวันนี้ได้: {data.stale_sessions.map((s) => s.label).join(", ")}
        </Alert>
      )}
      <div className="grid gap-4 lg:grid-cols-5">
        <div className="space-y-4 lg:col-span-3">
          {data.sessions.length === 0 && (
            <Card><Empty icon={<CalendarCheck2 className="size-12" />} title="วันนี้ยังไม่ได้เปิดรอบบริการ">เปิดรอบทางขวามือ แล้วเริ่ม Visit ได้เลย</Empty></Card>
          )}
          {data.sessions.map((s) => {
            const onIds = new Set(s.staff.map((d) => d.user));
            const others = data.staff_candidates.filter((u) => !onIds.has(u.id));
            return (
              <Card key={s.id}
                title={<>{s.kind === "mobile" ? "Mobile" : "ประจำที่"}{s.location_name && <span className="flex items-center gap-1 text-sm font-normal text-slate-500"><MapPin className="size-3.5" />{s.location_name}</span>}</>}
                actions={<>
                  <Badge tone="ok" label={`เปิด ${thdate(s.opened_at, "time")} น.`} />
                  <Button size="sm" variant="secondary" disabled={busy !== null} onClick={() => workAt(s.id)}>
                    <ClipboardList className="size-4" />คิวจุดนี้ ({s.unfinished})
                  </Button>
                  <LinkButton href={`/sessions/${s.id}`} size="sm" variant="danger">ปิดรอบ</LinkButton>
                </>}>
                <h3 className="mb-2 text-sm font-semibold text-slate-600">เจ้าหน้าที่ประจำรอบ ({s.staff.length})</h3>
                <ul className="mb-3 flex flex-wrap gap-2">
                  {s.staff.map((d) => (
                    <li key={d.user} className="flex items-center gap-2 rounded-full bg-slate-100 py-1 pl-3 pr-1 text-sm">
                      {d.username} <span className="text-xs text-slate-500">{thdate(d.started_at, "time")}</span>
                      <button aria-label={`${d.username} ออกจากรอบ`} disabled={busy !== null}
                        onClick={async () => {
                          if (await confirm({ title: `${d.username} ออกจากรอบนี้?`, body: "ระบบเก็บเวลาที่ประจำรอบไว้ เพิ่มกลับเข้ารอบได้ภายหลัง", confirm: "ออกจากรอบ" })) {
                            act("end", `sessions/${s.id}/duty/`, { user: d.user, action: "end" }, `${d.username} ออกจากรอบแล้ว`);
                          }
                        }}
                        className="rounded-full p-1 text-slate-500 hover:bg-white hover:text-rose-600"><UserMinus className="size-4" /></button>
                    </li>
                  ))}
                  {s.staff.length === 0 && <li className="text-sm text-slate-500">ยังไม่มี</li>}
                </ul>
                {others.length > 0 && <AddDuty others={others} busy={busy !== null} onAdd={(user, name) => act("add", `sessions/${s.id}/duty/`, { user, action: "add" }, `เพิ่ม ${name} เข้ารอบแล้ว`)} />}
              </Card>
            );
          })}
        </div>
        <div className="lg:col-span-2">
          {data.stale_sessions.length === 0 && (
            <OpenSession data={data} me={me} busy={busy !== null} onOpen={(body) => act("open", "sessions/", body, "เปิดรอบแล้ว")} />
          )}
        </div>
      </div>
    </div>
  );
}

function AddDuty({ others, busy, onAdd }: { others: Sessions["staff_candidates"]; busy: boolean; onAdd: (user: number, name: string) => void }) {
  const [user, setUser] = useState(String(others[0].id));
  return (
    <div className="flex flex-wrap gap-2">
      <label className="sr-only" htmlFor="add-duty">เพิ่มเจ้าหน้าที่</label>
      <select id="add-duty" className={`${inputClass} max-w-xs`} value={user} onChange={(e) => setUser(e.target.value)}>
        {others.map((u) => <option key={u.id} value={u.id}>{u.username}</option>)}
      </select>
      <Button variant="secondary" disabled={busy} onClick={() => onAdd(Number(user), others.find((o) => o.id === Number(user))?.username ?? "")}>
        <UserPlus className="size-4" />เพิ่มเข้ารอบ
      </Button>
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
  const mobile = kind === "mobile";
  const hasFixed = data.sessions.some((s) => s.kind === "fixed" && !s.location_name);

  return (
    <Card title={data.sessions.length ? "เปิดอีกจุด" : "เปิดรอบใหม่"} className="lg:sticky lg:top-24">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onOpen({ kind, location_name: place, latitude: lat, longitude: lng, staff }); }}>
        <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="ประเภทรอบ">
          {data.kinds.map((k) => (
            <button type="button" key={k.code} role="radio" aria-checked={kind === k.code} onClick={() => setKind(k.code)}
              className={`h-11 rounded-xl font-semibold ring-1 ring-inset ${kind === k.code ? "bg-brand-600 text-white ring-brand-600" : "bg-white text-slate-700 ring-slate-300"}`}>
              {k.label}
            </button>
          ))}
        </div>
        {!mobile && (
          <Field label="ชื่อจุด" hint={hasFixed ? "มีจุดประจำที่เปิดอยู่แล้ว ตั้งชื่อให้ต่างกัน" : "ไม่บังคับ ใช้เมื่อเปิดหลายจุดในคลินิก"}>
            <input className={inputClass} value={place} maxLength={200} onChange={(e) => setPlace(e.target.value)} placeholder="เช่น ห้องตรวจ 2" />
          </Field>
        )}
        {mobile && (
          <>
            <Field label="สถานที่" required><input className={inputClass} value={place} maxLength={200} onChange={(e) => setPlace(e.target.value)} placeholder="เช่น ตลาด, สถานศึกษา" /></Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="ละติจูด" hint="ไม่บังคับ"><input className={inputClass} inputMode="decimal" value={lat} onChange={(e) => setLat(e.target.value)} /></Field>
              <Field label="ลองจิจูด" hint="ไม่บังคับ"><input className={inputClass} inputMode="decimal" value={lng} onChange={(e) => setLng(e.target.value)} /></Field>
            </div>
          </>
        )}
        <fieldset>
          <legend className="mb-2 text-sm font-semibold text-slate-700">เจ้าหน้าที่ประจำรอบ</legend>
          <div className="flex flex-wrap gap-2">
            {data.staff_candidates.map((u) => (
              <button type="button" key={u.id} onClick={() => toggle(u.id)} aria-pressed={staff.includes(u.id)}
                className={`rounded-full px-3 py-1.5 text-sm ring-1 ring-inset ${staff.includes(u.id) ? "bg-brand-50 font-semibold text-brand-700 ring-brand-500" : "text-slate-600 ring-slate-300"}`}>
                {staff.includes(u.id) ? "✓ " : ""}{u.username}
              </button>
            ))}
          </div>
        </fieldset>
        <Button type="submit" size="lg" disabled={busy || ((mobile || hasFixed) && !place.trim())} className="w-full">
          <CalendarCheck2 className="size-4" />เปิดรอบ{mobile ? " Mobile" : data.sessions.length ? "จุดใหม่" : "วันนี้"}
        </Button>
      </form>
    </Card>
  );
}
