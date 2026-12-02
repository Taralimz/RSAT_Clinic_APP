"use client";

import { Building2, ClipboardList, Search, Truck, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";

import { useConfirm } from "@/components/feedback";
import { Alert, Badge, Button, Empty, LinkButton, Loading, Menu, PageHeader, Stepper, Tabs, inputClass } from "@/components/ui";
import { fetcher, post } from "@/lib/api";
import { minutesSince, thdate, waited } from "@/lib/format";
import type { Queue, QueueColumn, QueueEntry, ServicePoint } from "@/lib/types";
import { useAction } from "@/lib/useAction";

const LONG_WAIT_MINUTES = 30;

export default function QueuePage() {
  const { data, error, mutate } = useSWR<Queue>("queue/", fetcher, { refreshInterval: 15000 });
  const [filter, setFilter] = useState("");
  const [tab, setTab] = useState("waiting");
  const [, tick] = useState(0);

  useEffect(() => {
    const id = setInterval(() => tick((n) => n + 1), 30000); // wait times move on between refreshes
    return () => clearInterval(id);
  }, []);

  const columns = useMemo(() => {
    const f = filter.trim().toLowerCase();
    return (data?.columns ?? []).map((c) => ({
      ...c,
      entries: f ? c.entries.filter((e) => e.uic.toLowerCase().includes(f) || e.nickname.toLowerCase().includes(f)) : c.entries,
    }));
  }, [data, filter]);
  const total = data?.columns.reduce((n, c) => n + c.entries.length, 0) ?? 0;
  const { run } = useAction();
  // Points opened before D94 may share a name; the opening time tells them apart.
  const named = (p: ServicePoint) =>
    data!.points.filter((o) => o.label === p.label).length > 1 ? `${p.label} ${thdate(p.opened_at, "time")}` : p.label;
  const current = data?.points.find((p) => p.id === data.point);
  const pointName = current ? named(current) : "ทุกจุด";
  const choosePoint = (value: string) =>
    run("point", () => post("queue/point/", { point: value }), "").then(() => mutate());

  return (
    <>
      <PageHeader
        title="กระดานคิว"
        subtitle={data ? `${data.points.length > 1 ? `${pointName} · ` : ""}ผู้รับบริการ ${total} คน · อัปเดตเองทุก 15 วินาที` : "กำลังโหลด…"}
        actions={<>
          <LinkButton href="/sessions" variant="secondary">รอบบริการ</LinkButton>
          <LinkButton href="/clients/new" variant="primary"><UserPlus className="size-4" />ลงทะเบียน</LinkButton>
        </>}
      />
      {error && <Alert tone="error">โหลดกระดานคิวไม่สำเร็จ ระบบจะลองใหม่เอง</Alert>}
      {data && data.stale_sessions.length > 0 && (
        <Alert tone="error" title="ยังไม่ได้ปิดรอบของวันก่อน"
          action={<LinkButton href={`/sessions/${data.stale_sessions[0].id}`} variant="danger" size="sm">ตรวจและปิดรอบ</LinkButton>}>
          ต้องปิดก่อนจึงจะเปิดรอบวันนี้ได้
        </Alert>
      )}
      {data && data.points.length > 1 && (
        <nav aria-label="จุดบริการ">
          {/* Several points open today (D94): each sees its own queue, heads can see all. */}
          <Tabs value={data.point ? String(data.point) : "all"} onChange={choosePoint}
            tabs={[
              { value: "all", label: "ทุกจุด" },
              ...data.points.map((p) => ({
                value: String(p.id),
                label: <>{p.kind === "mobile" ? <Truck className="size-4" aria-hidden /> : <Building2 className="size-4" aria-hidden />}{named(p)}{p.mine && <span className="text-xs font-normal text-slate-500">(ฉันประจำ)</span>}</>,
                count: p.unfinished,
              })),
            ]} />
        </nav>
      )}
      {data && total > 0 && (
        <div className="relative mb-4 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" aria-hidden />
          <label htmlFor="queue-filter" className="sr-only">กรองด้วย UIC หรือชื่อเล่น</label>
          <input id="queue-filter" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="กรองด้วย UIC หรือชื่อเล่น" className={`${inputClass} pl-9`} />
        </div>
      )}
      {!data ? <Loading /> : total === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white">
          <Empty icon={<ClipboardList className="size-12" />} title="ยังไม่มีผู้รับบริการในคิว"
            action={<LinkButton href="/clients" variant="primary">ค้นหาหรือลงทะเบียนเพื่อเริ่ม Visit</LinkButton>}>
            เริ่ม Visit จากหน้าผู้รับบริการ แล้วเคสจะขึ้นที่นี่
          </Empty>
        </div>
      ) : (
        <>
          {/* Phones: one step at a time. */}
          <div className="md:hidden">
            <Tabs value={tab} onChange={setTab}
              tabs={columns.map((c) => ({ value: c.key, label: c.title, count: c.entries.length }))} />
            {columns.filter((c) => c.key === tab).map((c) => (
              <ColumnBody key={c.key} column={c} modules={data.modules} onChanged={() => mutate()} />
            ))}
          </div>
          {/* Larger screens: the whole board. */}
          <div className="hidden gap-4 overflow-x-auto pb-4 md:flex">
            {columns.map((c) => (
              <section key={c.key} aria-label={c.title} className="w-72 shrink-0 rounded-2xl bg-slate-100/80 p-3">
                <p className="h-4 text-xs text-slate-500">{c.group}</p>
                <h2 className="mb-3 flex items-center justify-between font-semibold text-slate-800">
                  {c.title}
                  <span className="rounded-full bg-white px-2.5 text-sm text-slate-600 shadow-sm">{c.entries.length}</span>
                </h2>
                <ColumnBody column={c} modules={data.modules} onChanged={() => mutate()} />
              </section>
            ))}
          </div>
        </>
      )}
    </>
  );
}

function ColumnBody({ column, modules, onChanged }: { column: QueueColumn; modules: Queue["modules"]; onChanged: () => void }) {
  if (column.entries.length === 0) return <p className="py-6 text-center text-sm text-slate-400">ไม่มีเคส</p>;
  return (
    <div className="space-y-2">
      {column.entries.map((e) => <Ticket key={`${e.visit}-${e.record}`} column={column} entry={e} modules={modules} onChanged={onChanged} />)}
    </div>
  );
}

function Ticket({ column, entry, modules, onChanged }: {
  column: QueueColumn; entry: QueueEntry; modules: Queue["modules"]; onChanged: () => void;
}) {
  const router = useRouter();
  const confirm = useConfirm();
  const { run, busy } = useAction();
  const long = minutesSince(entry.entered_at) > LONG_WAIT_MINUTES;
  const act = (key: string, path: string, body: object, done: string) =>
    run(key, () => post(path, body), done).then(onChanged);

  return (
    <article className={`rounded-xl border bg-white p-3 shadow-sm ${long ? "border-rose-200" : "border-slate-200"}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <Link href={`/clients/${entry.client}`} className="block truncate font-bold text-brand-700 hover:underline">{entry.uic}</Link>
          {entry.nickname && <p className="truncate text-sm text-slate-600">{entry.nickname}</p>}
        </div>
        <Menu items={[
          { label: "เปิดโปรไฟล์", onSelect: () => router.push(`/clients/${entry.client}`) },
          ...(entry.next_step && entry.link ? [{ label: `ข้ามไป ${entry.next_label} (บันทึกแล้ว)`, onSelect: () => act("next", `service-records/${entry.record}/step/`, { to: entry.next_step }, `ส่ง ${entry.uic} ไป ${entry.next_label} แล้ว`) }] : []),
          {
            label: "ออกก่อนรับบริการ", danger: true,
            onSelect: async () => {
              const ok = await confirm({ title: `บันทึกว่า ${entry.uic} ออกก่อนรับบริการ?`, body: "บริการที่ยังค้างของ Visit นี้จะถูกยกเลิก และย้อนกลับไม่ได้", confirm: "บันทึกว่าออกก่อน", danger: true });
              if (ok) act("left", `visits/${entry.visit}/move/`, { to: "left" }, `บันทึกว่า ${entry.uic} ออกก่อนรับบริการแล้ว`);
            },
          },
        ]} />
      </div>
      <div className="mt-1 flex items-center gap-2">
        <span className={`text-xs ${long ? "font-semibold text-rose-700" : "text-slate-500"}`}>รอ {waited(entry.entered_at)}</span>
        {long && <Badge tone="danger" label="รอนาน" />}
      </div>
      {entry.steps.length > 0 && <div className="mt-2"><Stepper compact steps={entry.steps} current={entry.step} /></div>}

      <div className="mt-3 flex flex-col gap-1.5">
        {column.key === "waiting" && modules.map((m) => (
          <Button key={m.code} size="sm" disabled={busy !== null} onClick={() => act("start", `visits/${entry.visit}/services/`, { module: m.code }, `เริ่ม${m.name}ให้ ${entry.uic} แล้ว`)}>
            เริ่ม {m.name}
          </Button>
        ))}
        {entry.link && <LinkButton href={entry.link.url} size="sm" variant="primary" legacy>{entry.link.label}</LinkButton>}
        {entry.next_step && !entry.link && (
          <Button size="sm" disabled={busy !== null} onClick={() => act("next", `service-records/${entry.record}/step/`, { to: entry.next_step }, `ส่ง ${entry.uic} ไป ${entry.next_label} แล้ว`)}>
            ไป {entry.next_label}
          </Button>
        )}
        {entry.next_step && entry.link && (
          <Button size="sm" variant="secondary" disabled={busy !== null} onClick={() => act("next", `service-records/${entry.record}/step/`, { to: entry.next_step }, `ส่ง ${entry.uic} ไป ${entry.next_label} แล้ว`)}>
            เสร็จขั้นนี้ → {entry.next_label}
          </Button>
        )}
        {entry.can_finish && (
          <Button size="sm" variant="success" disabled={busy !== null} onClick={() => act("done", `visits/${entry.visit}/move/`, { to: "done" }, `จบ Visit ของ ${entry.uic} แล้ว`)}>
            จบ Visit
          </Button>
        )}
      </div>
    </article>
  );
}
