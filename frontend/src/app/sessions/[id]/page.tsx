"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";

import { Alert, Badge, Button, Card, Empty, Loading, PageHeader } from "@/components/ui";
import { ApiError, fetcher, post } from "@/lib/api";
import { thdate } from "@/lib/format";
import type { SessionSummary } from "@/lib/types";

export default function CloseSessionPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data, error } = useSWR<SessionSummary>(`sessions/${id}/summary/`, fetcher, { refreshInterval: 15000 });
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  if (error instanceof ApiError && error.status === 404) return <Alert tone="error">ไม่พบรอบบริการนี้</Alert>;
  if (!data) return <Loading />;

  async function close() {
    if (!window.confirm(`ปิดรอบ ${data!.session.label}?`)) return;
    setBusy(true);
    try {
      await post(`sessions/${id}/close/`);
      router.push("/sessions");
    } catch (e) {
      setProblem(e instanceof ApiError ? e.data?.detail ?? e.message : "ปิดรอบไม่สำเร็จ");
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader back={{ href: "/app/sessions", label: "รอบบริการ" }} title={`ปิดรอบ ${data.session.label}`}
        subtitle="ตรวจสรุปของรอบก่อนปิด หลังปิดแล้วเริ่ม Visit ในรอบนี้ไม่ได้อีก" />
      {problem && <Alert tone="error">{problem}</Alert>}
      {!data.session.open && <Alert tone="info">รอบนี้ปิดแล้ว</Alert>}
      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {data.counts.map((c) => (
          <div key={c.label} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-3xl font-bold">{c.count}</div>
            <div className="text-sm text-slate-500">{c.label}</div>
          </div>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title={`เคสที่ต้องจัดการก่อนปิด (${data.blocking.length})`} className={`lg:col-span-2 ${data.blocking.length ? "border-amber-300" : ""}`}>
          {data.blocking.length === 0 ? <Empty>ไม่มี</Empty> : (
            <>
              <p className="mb-2 text-sm text-slate-500">เลื่อนขั้นให้ถึงขั้นรอผล จบ Visit หรือบันทึกว่าออกก่อนรับบริการ ที่กระดานคิว</p>
              <ul className="mb-3 divide-y divide-slate-100 text-sm">
                {data.blocking.map((v) => (
                  <li key={v.visit} className="flex items-center justify-between py-2">
                    <Link className="font-semibold text-brand-600 hover:underline" href={`/clients/${v.client}`}>{v.uic}</Link>
                    <Badge code={v.code} label={v.label} />
                  </li>
                ))}
              </ul>
              <Link href="/queue" className="text-sm font-semibold text-brand-600 underline">ไปกระดานคิว</Link>
            </>
          )}
          {data.waiting_results > 0 && <p className="mt-3 text-sm text-sky-800">มี {data.waiting_results} เคสที่รอผลอยู่ จะยังอยู่บนกระดานคิวหลังปิดรอบ</p>}
        </Card>
        <div className="space-y-4">
          <Card title="เจ้าหน้าที่ประจำรอบ">
            <ul className="divide-y divide-slate-100 text-sm">
              {data.staff.map((d, i) => (
                <li key={`${d.user}-${i}`} className="flex justify-between py-2">
                  <span>{d.username}</span>
                  <span className="text-slate-500">{thdate(d.started_at, "time")}–{d.ended_at ? thdate(d.ended_at, "time") : "ปัจจุบัน"}</span>
                </li>
              ))}
            </ul>
          </Card>
          {data.session.open && (
            <Button variant="danger" className="w-full" disabled={busy || data.blocking.length > 0} onClick={close}>ปิดรอบ</Button>
          )}
        </div>
      </div>
    </>
  );
}
