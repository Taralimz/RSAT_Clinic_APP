"use client";

import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";

import { Alert, Badge, Button, Card, Empty, Field, LinkButton, Loading, PageHeader, inputClass } from "@/components/ui";
import { ApiError, fetcher, post } from "@/lib/api";
import { thdate } from "@/lib/format";
import type { Profile } from "@/lib/types";

export default function ClientProfilePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data: p, error, mutate } = useSWR<Profile>(`clients/${id}/`, fetcher);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function act(path: string, body: object, then?: () => void) {
    setBusy(true);
    setProblem("");
    try {
      await post(path, body);
      await mutate();
      then?.();
    } catch (e) {
      setProblem(e instanceof ApiError ? e.data?.detail ?? e.message : "บันทึกไม่สำเร็จ");
    } finally {
      setBusy(false);
    }
  }

  if (error instanceof ApiError && error.status === 404) return <Alert tone="error">ไม่พบผู้รับบริการนี้ หรือคุณไม่มีสิทธิ์เข้าถึง</Alert>;
  if (!p) return <Loading />;

  return (
    <>
      <PageHeader
        back={{ href: "/app/clients", label: "รายชื่อผู้รับบริการ" }}
        title={p.client.uic}
        subtitle={[p.client.nickname && `ชื่อเล่น ${p.client.nickname}`, `สิทธิ${p.insurance.label || "การรักษา ยังไม่ระบุ"}`, "แสดงเฉพาะข้อมูลของสาขานี้"].filter(Boolean).join(" · ")}
        actions={<LinkButton href={`/clients/${p.client.id}/`} size="sm" variant="ghost">เปิดหน้าเดิม</LinkButton>}
      />
      {problem && <Alert tone="error">{problem}</Alert>}
      {p.alerts.length > 0 && (
        <Alert tone="warn">
          <strong>ต้องดำเนินการ</strong>
          <ul className="mt-1 list-disc pl-5">
            {p.alerts.map((a) => <li key={a.text + a.url}>{a.url ? <a className="underline" href={a.url}>{a.text}</a> : a.text}</li>)}
          </ul>
        </Alert>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card title="Visit วันนี้">
            {p.unfinished ? (
              <div className="space-y-3">
                <p className="text-sm">มี Visit ที่ยังไม่เสร็จ <Badge code={p.unfinished.code} label={p.unfinished.label} /></p>
                <div className="flex flex-wrap gap-2">
                  {p.addable_modules.map((m) => (
                    <Button key={m.code} disabled={busy} onClick={() => act(`clients/${p.client.id}/services/`, { module: m.code })}>
                      เพิ่มบริการ {m.name}
                    </Button>
                  ))}
                  <Button variant="secondary" onClick={() => router.push("/queue")}>ดูกระดานคิว</Button>
                </div>
              </div>
            ) : p.start_visit ? (
              <StartVisit profile={p} busy={busy} onStart={(body) => act(`clients/${p.client.id}/visits/`, body, () => router.push("/queue"))} />
            ) : (
              <Empty>ไม่มี Visit ที่กำลังดำเนินการ</Empty>
            )}
          </Card>

          {p.sections.map((s) => (
            <Card key={s.module.code} title={s.module.name}
              actions={s.links.map((l) => <LinkButton key={l.url} href={l.url} size="sm">{l.label}</LinkButton>)}>
              <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
                {s.lines.map((l) => (
                  <div key={l.label} className="contents">
                    <dt className="text-slate-500">{l.label}</dt>
                    <dd className="font-medium">{l.value}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          ))}

          {p.episodes.length > 0 && (
            <Card title="การดูแลต่อเนื่อง">
              <ul className="divide-y divide-slate-100 text-sm">
                {p.episodes.map((e) => (
                  <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <span>{e.module}</span>
                    <span className="flex items-center gap-2">
                      <Badge code={e.code} label={e.label} />
                      {thdate(e.started_on)}{e.ended_on && ` – ${thdate(e.ended_on)}`}
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card title="ประวัติ">
            {p.timeline.length === 0 ? <Empty>ยังไม่มีประวัติที่สาขานี้</Empty> : (
              <ol className="relative space-y-4 border-l border-slate-200 pl-5">
                {p.timeline.map((t, i) => (
                  <li key={`${t.at}-${i}`}>
                    <span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-brand-500" />
                    <time className="text-xs text-slate-500">{thdate(t.at, "datetime")}</time>
                    <p className="font-medium">{t.url ? <a className="text-brand-600 hover:underline" href={t.url}>{t.title}</a> : t.title}</p>
                    {t.detail && <p className="text-sm text-slate-500">{t.detail}</p>}
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>

        <aside className="space-y-4">
          <Card title="ข้อมูลผู้รับบริการ" actions={<LinkButton href={`/clients/${p.client.id}/`} size="sm" variant="ghost">แก้ไข</LinkButton>}>
            <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 text-sm">
              <dt className="text-slate-500">สิทธิการรักษา</dt><dd>{p.insurance.label || "ยังไม่ระบุ"}</dd>
              {p.identifiers.map((i) => (
                <div key={i.code} className="contents">
                  <dt className="text-slate-500">{i.label} ของสาขานี้</dt>
                  <dd>{i.recorded ? "บันทึกแล้ว" : "ยังไม่มี"}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-3 text-xs text-slate-500">ชื่อ เลขบัตร และ HN เปิดดูได้ที่หน้าเดิม ทุกการเปิดดูถูกบันทึก</p>
          </Card>

          {p.appointments && (
            <Card title="นัดหมาย" actions={<LinkButton href={`/clients/${p.client.id}/`} size="sm">+ นัดใหม่</LinkButton>}>
              {p.appointments.length === 0 ? <Empty>ไม่มีนัด</Empty> : (
                <ul className="divide-y divide-slate-100 text-sm">
                  {p.appointments.map((a) => (
                    <li key={a.id} className="flex items-center justify-between gap-2 py-2">
                      <a className="hover:underline" href={`/appointments/${a.id}/`}>
                        <span className="font-medium">{thdate(a.due_date)}</span>
                        <span className="block text-xs text-slate-500">{a.type}{a.module && ` · ${a.module}`}</span>
                      </a>
                      <Badge code={a.code} label={a.label} />
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          )}

          {p.referrals && (
            <Card title="ส่งต่อ" actions={p.can_refer ? <LinkButton href={`/clients/${p.client.id}/`} size="sm">+ ส่งต่อ</LinkButton> : undefined}>
              {p.referrals.length === 0 ? <Empty>ไม่มีการส่งต่อ</Empty> : (
                <ul className="divide-y divide-slate-100 text-sm">
                  {p.referrals.map((r) => (
                    <li key={r.id} className="flex items-center justify-between gap-2 py-2">
                      <a className="hover:underline" href={`/referrals/${r.id}/`}>
                        <span className="font-medium">{r.reason}</span>
                        <span className="block text-xs text-slate-500">{r.destination}</span>
                      </a>
                      <Badge code={r.code} label={r.label} />
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          )}
        </aside>
      </div>
    </>
  );
}

function StartVisit({ profile, busy, onStart }: {
  profile: Profile; busy: boolean; onStart: (body: object) => void;
}) {
  const sv = profile.start_visit!;
  const [session, setSession] = useState(String(sv.sessions[0]?.id ?? ""));
  const [source, setSource] = useState(sv.sources[0]?.code ?? "");
  const [detail, setDetail] = useState("");
  const [module, setModule] = useState(sv.modules[0]?.code ?? "");

  if (sv.sessions.length === 0) {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-slate-500">ยังไม่มีรอบบริการที่เปิดอยู่ของวันนี้</p>
        <LinkButton href="/app/sessions" size="sm">เปิดรอบบริการ</LinkButton>
      </div>
    );
  }
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onStart({ session, source, source_detail: detail, module }); }}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="รอบบริการ">
          <select className={inputClass} value={session} onChange={(e) => setSession(e.target.value)}>
            {sv.sessions.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </select>
        </Field>
        <Field label="บริการแรก">
          <select className={inputClass} value={module} onChange={(e) => setModule(e.target.value)}>
            <option value="">ยังไม่เลือก (เลือกที่กระดานคิว)</option>
            {sv.modules.map((m) => <option key={m.code} value={m.code}>{m.name}</option>)}
          </select>
        </Field>
        <Field label="ที่มาของเคส">
          <select className={inputClass} value={source} onChange={(e) => setSource(e.target.value)}>
            {sv.sources.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}
          </select>
        </Field>
        <Field label="รายละเอียดที่มา" hint="เช่น แพลตฟอร์มออนไลน์">
          <input className={inputClass} value={detail} maxLength={100} onChange={(e) => setDetail(e.target.value)} />
        </Field>
      </div>
      <Button type="submit" disabled={busy}>เริ่ม Visit</Button>
    </form>
  );
}
