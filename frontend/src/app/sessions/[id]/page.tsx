"use client";

import { CheckCircle2, ClipboardList } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import useSWR from "swr";

import { useConfirm } from "@/components/feedback";
import { Alert, Badge, Button, Card, Empty, LinkButton, Loading, PageHeader, Stat } from "@/components/ui";
import { ApiError, fetcher, post } from "@/lib/api";
import { thdate } from "@/lib/format";
import type { SessionSummary } from "@/lib/types";
import { useAction } from "@/lib/useAction";

export default function CloseSessionPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const confirm = useConfirm();
  const { run, busy } = useAction();
  const { data, error } = useSWR<SessionSummary>(`sessions/${id}/summary/`, fetcher, { refreshInterval: 15000 });

  if (error instanceof ApiError && error.status === 404) return <Alert tone="error">ไม่พบรอบบริการนี้</Alert>;
  if (!data) return <Loading />;
  const ready = data.blocking.length === 0;

  async function close() {
    if (!(await confirm({ title: `ปิดรอบ ${data!.session.label}?`, body: "หลังปิดแล้วเริ่ม Visit ในรอบนี้ไม่ได้อีก เคสที่รอผลจะยังอยู่บนกระดานคิว", confirm: "ปิดรอบ", danger: true }))) return;
    const done = await run("close", () => post(`sessions/${id}/close/`), "ปิดรอบแล้ว");
    if (done !== undefined) router.push("/sessions");
  }

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader back={{ href: "/sessions", label: "รอบบริการ" }} title={`ปิดรอบ ${data.session.label}`}
        subtitle="ตรวจสรุปของรอบก่อนปิด" />
      {!data.session.open && <Alert tone="ok">รอบนี้ปิดแล้ว</Alert>}
      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {data.counts.map((c) => <Stat key={c.label} value={c.count} label={c.label} />)}
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {ready ? (
            <Alert tone="ok" title={<span className="flex items-center gap-2"><CheckCircle2 className="size-4" />พร้อมปิดรอบ</span>}>
              ไม่มีเคสค้างก่อนขั้นรอผล{data.waiting_results > 0 && ` · ${data.waiting_results} เคสที่รอผลจะยังอยู่บนกระดานคิว`}
            </Alert>
          ) : (
            <Card title={`ต้องจัดการก่อนปิด ${data.blocking.length} เคส`} className="border-amber-300"
              actions={<LinkButton href="/queue" size="sm" variant="primary"><ClipboardList className="size-4" />ไปกระดานคิว</LinkButton>}>
              <p className="mb-3 text-sm text-slate-600">ให้แต่ละเคสถึงขั้นรอผล จบ Visit หรือบันทึกว่าออกก่อนรับบริการ</p>
              <ul className="divide-y divide-slate-100">
                {data.blocking.map((v) => (
                  <li key={v.visit} className="flex items-center justify-between py-2.5">
                    <Link className="font-semibold text-brand-700 hover:underline" href={`/clients/${v.client}`}>{v.uic}</Link>
                    <Badge code={v.code} label={v.label} />
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
        <div className="space-y-4">
          <Card title="เจ้าหน้าที่ประจำรอบ">
            {data.staff.length === 0 ? <Empty>ไม่มี</Empty> : (
              <ul className="divide-y divide-slate-100 text-sm">
                {data.staff.map((d, i) => (
                  <li key={`${d.user}-${i}`} className="flex justify-between py-2">
                    <span className="font-medium">{d.username}</span>
                    <span className="text-slate-500">{thdate(d.started_at, "time")}–{d.ended_at ? thdate(d.ended_at, "time") : "ปัจจุบัน"}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          {data.session.open && (
            <Button variant="danger" size="lg" className="w-full" disabled={busy !== null || !ready} onClick={close}>
              {ready ? "ปิดรอบ" : "ยังปิดไม่ได้ จัดการเคสค้างก่อน"}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
