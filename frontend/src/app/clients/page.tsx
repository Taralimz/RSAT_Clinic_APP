"use client";

import { ChevronRight, Search, UserPlus, Users } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";

import { Card, Empty, LinkButton, Loading, PageHeader, inputClass } from "@/components/ui";
import { fetcher } from "@/lib/api";
import type { ClientRow, Page } from "@/lib/types";

export default function ClientsPage() {
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    const id = setTimeout(() => { setQuery(text.trim()); setPage(1); }, 300);
    return () => clearTimeout(id);
  }, [text]);

  const { data, isValidating } = useSWR<Page<ClientRow>>(
    `clients/?q=${encodeURIComponent(query)}&page=${page}`, fetcher, { keepPreviousData: true },
  );
  const pages = data ? Math.max(1, Math.ceil(data.count / 50)) : 1;

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="ผู้รับบริการ" subtitle={data ? `ทั้งหมด ${data.count} คนในสาขานี้` : undefined}
        actions={<LinkButton href="/clients/new" variant="primary"><UserPlus className="size-4" />ลงทะเบียน</LinkButton>} />
      <div className="relative mb-4" role="search">
        <Search className="pointer-events-none absolute left-4 top-1/2 size-5 -translate-y-1/2 text-slate-400" aria-hidden />
        <label className="sr-only" htmlFor="q">ค้นหาด้วย UIC หรือ HN</label>
        <input id="q" autoFocus value={text} onChange={(e) => setText(e.target.value)}
          placeholder="พิมพ์ UIC (ต้น ๆ ก็ได้) หรือ HN ของสาขานี้" className={`${inputClass} h-12 pl-12 text-base`} />
        {isValidating && <span className="absolute right-4 top-1/2 -translate-y-1/2 text-xs text-slate-400">กำลังค้นหา…</span>}
      </div>
      <Card padded={false}>
        {!data ? <div className="p-5"><Loading /></div> : data.results.length === 0 ? (
          <Empty icon={<Users className="size-12" />} title={query ? `ไม่พบ "${query}"` : "ยังไม่มีผู้รับบริการ"}
            action={<LinkButton href="/clients/new" variant="primary">ลงทะเบียนใหม่</LinkButton>}>
            {query ? "ตรวจตัวสะกดของ UIC หรือ HN อีกครั้ง หรือลงทะเบียนเป็นรายใหม่" : undefined}
          </Empty>
        ) : (
          <ul className="divide-y divide-slate-100">
            {data.results.map((c) => (
              <li key={c.id}>
                <Link href={`/clients/${c.id}`} className="flex items-center gap-4 px-5 py-4 transition hover:bg-brand-50">
                  <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-brand-50 font-bold text-brand-700">{(c.nickname || c.uic).slice(0, 1)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block font-semibold text-slate-900">{c.uic}</span>
                    <span className="block truncate text-sm text-slate-500">{c.nickname || "ไม่มีชื่อเล่น"}</span>
                  </span>
                  <ChevronRight className="size-5 text-slate-300" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {data && pages > 1 && (
        <nav className="mt-4 flex items-center justify-center gap-3 text-sm" aria-label="หน้า">
          <button disabled={page <= 1} onClick={() => setPage(page - 1)} className="h-10 rounded-xl px-4 font-semibold ring-1 ring-slate-300 disabled:opacity-40">ก่อนหน้า</button>
          <span className="text-slate-500">หน้า {page} / {pages}</span>
          <button disabled={page >= pages} onClick={() => setPage(page + 1)} className="h-10 rounded-xl px-4 font-semibold ring-1 ring-slate-300 disabled:opacity-40">ถัดไป</button>
        </nav>
      )}
    </div>
  );
}
