"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";

import { Alert, Badge, Button, Empty, LinkButton, Loading, PageHeader } from "@/components/ui";
import { ApiError, fetcher, post } from "@/lib/api";
import { minutesSince, waited } from "@/lib/format";
import type { Queue, QueueColumn, QueueEntry } from "@/lib/types";

const LONG_WAIT_MINUTES = 30;

export default function QueuePage() {
  const { data, error, mutate } = useSWR<Queue>("queue/", fetcher, { refreshInterval: 15000 });
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [, tick] = useState(0);

  // Wait times move on between refreshes.
  useEffect(() => {
    const id = setInterval(() => tick((n) => n + 1), 30000);
    return () => clearInterval(id);
  }, []);

  async function act(key: string, path: string, body: object, confirmText?: string) {
    if (confirmText && !window.confirm(confirmText)) return;
    setBusy(key);
    setProblem("");
    try {
      await post(path, body);
      await mutate();
    } catch (e) {
      setProblem(e instanceof ApiError ? e.data?.detail ?? e.message : "บันทึกไม่สำเร็จ ลองอีกครั้ง");
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHeader
        title="กระดานคิว"
        subtitle="อัปเดตเองทุก 15 วินาที · เวลาที่แสดงคือเวลารอในขั้นปัจจุบัน"
        actions={<>
          <Link href="/sessions" className="inline-flex h-10 items-center rounded-lg px-4 font-semibold text-brand-600 ring-1 ring-inset ring-brand-600/40 hover:bg-brand-50">รอบบริการ</Link>
          <Link href="/clients/new" className="inline-flex h-10 items-center rounded-lg bg-brand-600 px-4 font-semibold text-white hover:bg-brand-700">+ ลงทะเบียน</Link>
        </>}
      />
      {problem && <Alert tone="error">{problem}</Alert>}
      {error && <Alert tone="error">โหลดกระดานคิวไม่สำเร็จ</Alert>}
      {data && data.stale_sessions.length > 0 && (
        <Alert tone="error">
          <strong>ยังไม่ได้ปิดรอบของวันก่อน</strong> ต้องปิดก่อนจึงจะเปิดรอบวันนี้ได้:{" "}
          {data.stale_sessions.map((s) => (
            <Link key={s.id} href={`/sessions/${s.id}`} className="ml-2 underline">{s.label}</Link>
          ))}
        </Alert>
      )}
      {!data ? <Loading /> : (
        <div className="flex gap-4 overflow-x-auto pb-4 max-md:flex-col">
          {data.columns.map((column) => (
            <Column key={column.key} column={column} modules={data.modules} busy={busy} act={act} />
          ))}
        </div>
      )}
    </>
  );
}

function Column({ column, modules, busy, act }: {
  column: QueueColumn;
  modules: Queue["modules"];
  busy: string | null;
  act: (key: string, path: string, body: object, confirmText?: string) => void;
}) {
  return (
    <section aria-label={column.title} className="w-full shrink-0 rounded-2xl bg-slate-100 p-3 md:w-64">
      {column.group && <p className="text-xs text-slate-500">{column.group}</p>}
      <h2 className="mb-3 flex items-center justify-between font-semibold text-slate-800">
        {column.title}
        <span className="rounded-full bg-white px-2 text-sm text-slate-600 shadow-sm">{column.entries.length}</span>
      </h2>
      {column.entries.length === 0 && <Empty>ไม่มีเคส</Empty>}
      <div className="space-y-2">
        {column.entries.map((entry) => (
          <Ticket key={`${entry.visit}-${entry.record}`} column={column} entry={entry} modules={modules} busy={busy} act={act} />
        ))}
      </div>
    </section>
  );
}

function Ticket({ column, entry, modules, busy, act }: {
  column: QueueColumn;
  entry: QueueEntry;
  modules: Queue["modules"];
  busy: string | null;
  act: (key: string, path: string, body: object, confirmText?: string) => void;
}) {
  const key = `${entry.visit}-${entry.record}`;
  const long = minutesSince(entry.entered_at) > LONG_WAIT_MINUTES;
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
      <div className="flex items-baseline justify-between gap-2">
        <Link href={`/clients/${entry.client}`} className="font-bold text-brand-600 hover:underline">{entry.uic}</Link>
        {long && <Badge tone="danger" label="รอนาน" />}
      </div>
      {entry.nickname && <p className="text-sm text-slate-600">{entry.nickname}</p>}
      <p className={`text-xs ${long ? "font-semibold text-rose-700" : "text-slate-500"}`}>รอ {waited(entry.entered_at)}</p>
      <div className="mt-3 flex flex-wrap gap-1.5">
        {entry.link && <LinkButton href={entry.link.url} size="sm">{entry.link.label}</LinkButton>}
        {column.key === "waiting" && modules.map((m) => (
          <Button key={m.code} size="sm" disabled={busy === key} onClick={() => act(key, `visits/${entry.visit}/services/`, { module: m.code })}>
            เริ่ม {m.name}
          </Button>
        ))}
        {entry.next_step && entry.record && (
          <Button size="sm" disabled={busy === key} onClick={() => act(key, `service-records/${entry.record}/step/`, { to: entry.next_step })}>
            ไป {entry.next_label}
          </Button>
        )}
        {entry.can_finish && (
          <Button size="sm" variant="success" disabled={busy === key} onClick={() => act(key, `visits/${entry.visit}/move/`, { to: "done" })}>
            จบ Visit
          </Button>
        )}
        <Button
          size="sm" variant="danger" disabled={busy === key}
          onClick={() => act(key, `visits/${entry.visit}/move/`, { to: "left" }, `บันทึกว่า ${entry.uic} ออกก่อนรับบริการ? บริการที่ค้างจะถูกยกเลิก`)}
        >
          ออกก่อน
        </Button>
      </div>
    </article>
  );
}
