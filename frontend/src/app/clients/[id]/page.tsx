"use client";

import { AlertTriangle, CalendarClock, History, LayoutGrid, Play, Send, ShieldCheck, Stethoscope } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";

import { Alert, Badge, Button, Card, Empty, Field, LinkButton, Loading, Stepper, Tabs, inputClass } from "@/components/ui";
import { ApiError, fetcher, post } from "@/lib/api";
import { thdate } from "@/lib/format";
import type { Profile } from "@/lib/types";
import { useAction } from "@/lib/useAction";

type Tab = "overview" | "history" | "follow";

export default function ClientProfilePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data: p, error, mutate } = useSWR<Profile>(`clients/${id}/`, fetcher);
  const { run, busy } = useAction();
  const [tab, setTab] = useState<Tab>("overview");

  if (error instanceof ApiError && error.status === 404) {
    return <Alert tone="error" title="ไม่พบผู้รับบริการนี้">หรือคุณไม่มีสิทธิ์เข้าถึงข้อมูลของสาขานี้</Alert>;
  }
  if (!p) return <Loading rows={4} />;

  const legacy = `/clients/${p.client.id}/`;
  const followCount = (p.appointments?.length ?? 0) + (p.referrals?.length ?? 0);

  return (
    <>
      <a href="/app/clients" className="mb-3 inline-block text-sm font-medium text-brand-600 hover:underline">← รายชื่อผู้รับบริการ</a>

      {/* Who this is, at a glance. */}
      <section className="mb-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-center gap-4">
            <div className="flex size-14 items-center justify-center rounded-2xl bg-brand-50 text-xl font-bold text-brand-700">
              {(p.client.nickname || p.client.uic).slice(0, 1)}
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">{p.client.uic}</h1>
              <p className="text-slate-500">{p.client.nickname ? `ชื่อเล่น ${p.client.nickname}` : "ไม่มีชื่อเล่น"}</p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Badge tone={p.insurance.label ? "info" : "muted"} label={`สิทธิ: ${p.insurance.label || "ยังไม่ระบุ"}`} />
            {p.identifiers.map((i) => <Badge key={i.code} tone={i.recorded ? "ok" : "muted"} label={`${i.label}: ${i.recorded ? "มีแล้ว" : "ยังไม่มี"}`} />)}
            {p.unfinished && <Badge code={p.unfinished.code} label={p.unfinished.label} />}
          </div>
        </div>
        <p className="mt-3 flex items-center gap-1.5 text-xs text-slate-500">
          <ShieldCheck className="size-3.5" aria-hidden /> แสดงเฉพาะข้อมูลของสาขานี้ · ชื่อจริงและเลขบัตรเปิดดูได้ที่ <a href={legacy} className="underline">หน้าเดิม</a> และทุกครั้งถูกบันทึก
        </p>
      </section>

      {p.alerts.length > 0 && (
        <Alert tone="warn" title={<span className="flex items-center gap-2"><AlertTriangle className="size-4" />ต้องดำเนินการ</span>}>
          <ul className="mt-1 list-disc pl-5">
            {p.alerts.map((a) => <li key={a.text + a.url}>{a.url ? <a className="font-medium underline" href={a.url}>{a.text}</a> : a.text}</li>)}
          </ul>
        </Alert>
      )}

      {/* Today: what is happening and what to do next. */}
      <Card title="วันนี้" icon={<Play className="size-4 text-brand-600" />} className="mb-4">
        {p.unfinished ? (
          <div className="space-y-4">
            {p.services_today.map((s) => (
              <div key={s.record} className="rounded-xl bg-slate-50 p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <p className="font-semibold">{s.module.name}</p>
                  <Badge code={s.code} label={s.step_label || s.label} />
                </div>
                {s.steps.length > 0 && <Stepper steps={s.steps} current={s.step} />}
                {s.link && (
                  <div className="mt-4">
                    <LinkButton href={s.link.url} variant="primary" legacy>{s.link.label}</LinkButton>
                  </div>
                )}
              </div>
            ))}
            {p.services_today.length === 0 && <p className="text-sm text-slate-600">มาถึงแล้ว รอเลือกบริการ</p>}
            <div className="flex flex-wrap gap-2">
              {p.addable_modules.map((m) => (
                <Button key={m.code} variant={p.services_today.length ? "secondary" : "primary"} disabled={busy !== null}
                  onClick={() => run("add", () => post(`clients/${p.client.id}/services/`, { module: m.code }), `เพิ่ม${m.name}แล้ว`).then(() => mutate())}>
                  + {m.name}
                </Button>
              ))}
              <LinkButton href="/queue" variant="ghost">ดูกระดานคิว</LinkButton>
            </div>
          </div>
        ) : p.start_visit ? (
          <StartVisit profile={p} busy={busy !== null}
            onStart={(body) => run("start", () => post(`clients/${p.client.id}/visits/`, body), "เริ่ม Visit แล้ว").then((ok) => ok !== undefined && router.push("/queue"))} />
        ) : (
          <Empty>ไม่มี Visit ที่กำลังดำเนินการ</Empty>
        )}
      </Card>

      <Tabs<Tab> value={tab} onChange={setTab} tabs={[
        { value: "overview", label: <><LayoutGrid className="size-4" />ภาพรวม</> },
        { value: "history", label: <><History className="size-4" />ประวัติ</>, count: p.timeline.length },
        { value: "follow", label: <><CalendarClock className="size-4" />นัดและส่งต่อ</>, count: followCount },
      ]} />

      {tab === "overview" && (
        <div className="grid gap-4 lg:grid-cols-2">
          {p.sections.length === 0 && p.episodes.length === 0 && <Card><Empty>ยังไม่มีข้อมูลบริการที่คุณมีสิทธิ์ดู</Empty></Card>}
          {p.sections.map((s) => (
            <Card key={s.module.code} title={s.module.name} icon={<Stethoscope className="size-4 text-brand-600" />}
              actions={s.links.map((l) => <LinkButton key={l.url} href={l.url} size="sm" legacy>{l.label}</LinkButton>)}>
              <dl className="grid grid-cols-2 gap-3">
                {s.lines.map((l) => (
                  <div key={l.label} className="rounded-xl bg-slate-50 p-3">
                    <dt className="text-xs text-slate-500">{l.label}</dt>
                    <dd className="mt-0.5 text-lg font-semibold text-slate-900">{l.value}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          ))}
          {p.episodes.length > 0 && (
            <Card title="การดูแลต่อเนื่อง">
              <ul className="divide-y divide-slate-100 text-sm">
                {p.episodes.map((e) => (
                  <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <span className="font-medium">{e.module}</span>
                    <span className="flex items-center gap-2 text-slate-600"><Badge code={e.code} label={e.label} />{thdate(e.started_on)}{e.ended_on && ` – ${thdate(e.ended_on)}`}</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      )}

      {tab === "history" && (
        <Card>
          {p.timeline.length === 0 ? <Empty icon={<History className="size-10" />} title="ยังไม่มีประวัติที่สาขานี้" /> : (
            <ol className="relative space-y-5 border-l-2 border-slate-200 pl-6">
              {p.timeline.map((t, i) => (
                <li key={`${t.at}-${i}`} className="relative">
                  <span className="absolute -left-[31px] top-1 size-3 rounded-full border-2 border-white bg-brand-500 ring-2 ring-brand-100" />
                  <time className="text-xs font-medium text-slate-500">{thdate(t.at, "datetime")}</time>
                  <p className="font-semibold text-slate-900">{t.url ? <a className="hover:underline" href={t.url}>{t.title}</a> : t.title}</p>
                  {t.detail && <p className="text-sm text-slate-600">{t.detail}</p>}
                </li>
              ))}
            </ol>
          )}
        </Card>
      )}

      {tab === "follow" && (
        <div className="grid gap-4 lg:grid-cols-2">
          {p.appointments && (
            <Card title="นัดหมาย" icon={<CalendarClock className="size-4 text-brand-600" />} actions={<LinkButton href={legacy} size="sm" legacy>+ นัดใหม่</LinkButton>}>
              {p.appointments.length === 0 ? <Empty>ยังไม่มีนัด</Empty> : (
                <ul className="divide-y divide-slate-100">
                  {p.appointments.map((a) => (
                    <li key={a.id}>
                      <a href={`/appointments/${a.id}/`} className="flex items-center justify-between gap-2 py-3 hover:bg-slate-50">
                        <span><span className="font-semibold">{thdate(a.due_date, "long")}</span><span className="block text-sm text-slate-500">{a.type}{a.module && ` · ${a.module}`}</span></span>
                        <Badge code={a.code} label={a.label} />
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          )}
          {p.referrals && (
            <Card title="ส่งต่อ" icon={<Send className="size-4 text-brand-600" />} actions={p.can_refer ? <LinkButton href={legacy} size="sm" legacy>+ ส่งต่อ</LinkButton> : undefined}>
              {p.referrals.length === 0 ? <Empty>ยังไม่มีการส่งต่อ</Empty> : (
                <ul className="divide-y divide-slate-100">
                  {p.referrals.map((r) => (
                    <li key={r.id}>
                      <a href={`/referrals/${r.id}/`} className="flex items-center justify-between gap-2 py-3 hover:bg-slate-50">
                        <span><span className="font-semibold">{r.reason}</span><span className="block text-sm text-slate-500">{r.destination}</span></span>
                        <Badge code={r.code} label={r.label} />
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          )}
          {!p.appointments && !p.referrals && <Card><Empty>บทบาทของคุณไม่ได้ดูแลนัดหรือการส่งต่อ</Empty></Card>}
        </div>
      )}
    </>
  );
}

function StartVisit({ profile, busy, onStart }: { profile: Profile; busy: boolean; onStart: (body: object) => void }) {
  const sv = profile.start_visit!;
  const [session, setSession] = useState(String(sv.default_session ?? sv.sessions[0]?.id ?? ""));
  const [source, setSource] = useState(sv.sources[0]?.code ?? "");
  const [detail, setDetail] = useState("");
  const [module, setModule] = useState(sv.modules[0]?.code ?? "");

  if (sv.sessions.length === 0) {
    return (
      <Alert tone="warn" title="วันนี้ยังไม่ได้เปิดรอบบริการ" action={<LinkButton href="/sessions" variant="primary" size="sm">เปิดรอบวันนี้</LinkButton>}>
        ต้องเปิดรอบก่อนจึงจะเริ่ม Visit ได้
      </Alert>
    );
  }
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onStart({ session, source, source_detail: detail, module }); }}>
      <p className="text-sm text-slate-600">ผู้รับบริการมาถึงแล้ว? เลือกบริการแล้วกดเริ่ม ระบบจะส่งเข้ากระดานคิวให้</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="บริการ" required>
          <select className={inputClass} value={module} onChange={(e) => setModule(e.target.value)}>
            {sv.modules.map((m) => <option key={m.code} value={m.code}>{m.name}</option>)}
            <option value="">ยังไม่เลือก (เลือกภายหลังที่กระดานคิว)</option>
          </select>
        </Field>
        <Field label="ที่มาของเคส" required>
          <select className={inputClass} value={source} onChange={(e) => setSource(e.target.value)}>
            {sv.sources.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}
          </select>
        </Field>
        {sv.sessions.length > 1 && (
          <Field label="จุดบริการ" required>
            <select className={inputClass} value={session} onChange={(e) => setSession(e.target.value)}>
              {sv.sessions.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select>
          </Field>
        )}
        <Field label="รายละเอียดที่มา" hint="ไม่บังคับ เช่น ชื่อแพลตฟอร์มออนไลน์">
          <input className={inputClass} value={detail} maxLength={100} onChange={(e) => setDetail(e.target.value)} />
        </Field>
      </div>
      <Button type="submit" size="lg" disabled={busy}><Play className="size-4" />เริ่ม Visit</Button>
    </form>
  );
}
