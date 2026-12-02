"use client";

import {
  AlertTriangle, CalendarCheck2, ClipboardList, Clock, FlaskConical, Search, Stethoscope, UserPlus, Users,
} from "lucide-react";
import Link from "next/link";
import useSWR from "swr";

import { Alert, Card, LinkButton, Loading, Stat } from "@/components/ui";
import { fetcher } from "@/lib/api";
import { minutesSince, thdate } from "@/lib/format";
import type { Me, Queue, Sessions } from "@/lib/types";

function greeting() {
  const hour = new Date().getHours();
  return hour < 12 ? "สวัสดีตอนเช้า" : hour < 17 ? "สวัสดีตอนบ่าย" : "สวัสดีตอนเย็น";
}

export default function TodayPage() {
  const me = useSWR<Me>("me/", fetcher).data;
  const canQueue = !!me?.menu.queue;
  const queue = useSWR<Queue>(canQueue ? "queue/" : null, fetcher, { refreshInterval: 30000 }).data;
  const sessions = useSWR<Sessions>(canQueue ? "sessions/" : null, fetcher).data;
  if (!me) return <Loading />;

  const entries = queue?.columns.flatMap((c) => c.entries.map((e) => ({ ...e, column: c }))) ?? [];
  const waiting = queue?.columns.find((c) => c.key === "waiting")?.entries.length ?? 0;
  const inService = entries.filter((e) => e.column.key !== "waiting" && e.column.key !== "ready").length;
  const longWait = entries.filter((e) => minutesSince(e.entered_at) > 30).length;
  const open = sessions?.sessions ?? [];
  const stale = sessions?.stale_sessions ?? [];

  return (
    <>
      <div className="mb-6">
        <p className="text-sm text-slate-500">{thdate(new Date(), "long")} · {me.site?.name}</p>
        <h1 className="text-2xl font-bold text-slate-900 sm:text-3xl">{greeting()} {me.full_name || me.username}</h1>
      </div>

      {canQueue && stale.length > 0 && (
        <Alert tone="error" title="ยังไม่ได้ปิดรอบของวันก่อน"
          action={<LinkButton href={`/sessions/${stale[0].id}`} variant="danger" size="sm">ตรวจและปิดรอบ</LinkButton>}>
          ต้องปิดก่อนจึงจะเปิดรอบวันนี้ได้: {stale.map((s) => s.label).join(", ")}
        </Alert>
      )}
      {canQueue && sessions && stale.length === 0 && open.length === 0 && (
        <Alert tone="warn" title="วันนี้ยังไม่ได้เปิดรอบบริการ"
          action={<LinkButton href="/sessions" variant="primary" size="sm">เปิดรอบวันนี้</LinkButton>}>
          ต้องเปิดรอบก่อนจึงจะเริ่ม Visit ได้
        </Alert>
      )}

      {canQueue && (
        <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat icon={<Clock className="size-5" />} value={queue ? waiting : "…"} label="รอเลือกบริการ" href="/queue" />
          <Stat icon={<Stethoscope className="size-5" />} value={queue ? inService : "…"} label="กำลังรับบริการ" href="/queue" />
          <Stat icon={<AlertTriangle className="size-5" />} value={queue ? longWait : "…"} label="รอนานเกิน 30 นาที" tone={longWait ? "alert" : "default"} href="/queue" />
          <Stat icon={<CalendarCheck2 className="size-5" />} value={sessions ? open.length : "…"} label="รอบที่เปิดอยู่" href="/sessions" />
        </div>
      )}

      <h2 className="mb-3 text-lg font-semibold text-slate-900">เริ่มงาน</h2>
      <div className="mb-8 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4">
        {me.menu.register && <Action href="/clients/new" icon={<UserPlus />} title="ลงทะเบียน" text="ผู้รับบริการรายใหม่" primary />}
        {me.menu.clients && <Action href="/clients" icon={<Search />} title="ค้นหาผู้รับบริการ" text="ด้วย UIC หรือ HN" />}
        {me.menu.queue && <Action href="/queue" icon={<ClipboardList />} title="กระดานคิว" text="ดูว่าใครรออยู่ขั้นไหน" />}
        {me.menu.queue && <Action href="/sessions" icon={<CalendarCheck2 />} title="รอบบริการ" text="เปิด ปิดรอบ และเจ้าหน้าที่ประจำ" />}
        {me.menu.lab && <Action href="/lab/" legacy icon={<FlaskConical />} title="งาน Lab" text="เก็บตัวอย่าง รายงาน ยืนยันผล" />}
        {me.menu.appointments && <Action href="/appointments/" legacy icon={<CalendarCheck2 />} title="นัดหมาย" text="นัดวันนี้และขาดนัด" />}
        {me.menu.clients && !me.menu.queue && <Action href="/clients" icon={<Users />} title="เคสของฉัน" text="ผู้รับบริการที่ดูแล" />}
      </div>

      {canQueue && queue && entries.length > 0 && (
        <Card title="ผู้รับบริการที่รอนานที่สุด" actions={<LinkButton href="/queue" size="sm">ดูกระดานคิว</LinkButton>}>
          <ul className="divide-y divide-slate-100">
            {[...entries].sort((a, b) => minutesSince(b.entered_at) - minutesSince(a.entered_at)).slice(0, 5).map((e) => (
              <li key={`${e.visit}-${e.record}`} className="flex items-center justify-between gap-3 py-3">
                <Link href={`/clients/${e.client}`} className="font-semibold text-brand-700 hover:underline">{e.uic} <span className="font-normal text-slate-500">{e.nickname}</span></Link>
                <span className="text-sm text-slate-600">{e.step_label || e.column.title} · รอ {Math.round(minutesSince(e.entered_at))} นาที</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}

function Action({ href, icon, title, text, primary, legacy }: {
  href: string; icon: React.ReactNode; title: string; text: string; primary?: boolean; legacy?: boolean;
}) {
  const cls = `flex h-full flex-col gap-2 rounded-2xl border p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow ${primary ? "border-brand-600 bg-brand-600 text-white" : "border-slate-200 bg-white hover:border-brand-500"}`;
  const body = (
    <>
      <span className={`flex size-10 items-center justify-center rounded-xl ${primary ? "bg-white/20" : "bg-brand-50 text-brand-600"}`}>{icon}</span>
      <span className="font-semibold">{title}</span>
      <span className={`text-sm ${primary ? "text-white/80" : "text-slate-500"}`}>{text}</span>
    </>
  );
  return legacy ? <a href={href} className={cls}>{body}</a> : <Link href={href} className={cls}>{body}</Link>;
}
