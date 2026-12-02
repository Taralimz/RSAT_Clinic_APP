"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";

import { Card, Empty, Loading, PageHeader, inputClass } from "@/components/ui";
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

  const { data } = useSWR<Page<ClientRow>>(
    `clients/?q=${encodeURIComponent(query)}&page=${page}`, fetcher, { keepPreviousData: true },
  );
  const pages = data ? Math.max(1, Math.ceil(data.count / 50)) : 1;

  return (
    <>
      <PageHeader
        title="ผู้รับบริการ"
        subtitle="ค้นหาด้วย UIC (พิมพ์ต้น ๆ ได้) หรือ HN ของสาขานี้แบบเต็ม"
        actions={<Link href="/clients/new" className="inline-flex h-10 items-center rounded-lg bg-brand-600 px-4 font-semibold text-white hover:bg-brand-700">+ ลงทะเบียน</Link>}
      />
      <div className="mb-4" role="search">
        <label className="sr-only" htmlFor="q">ค้นหาด้วย UIC หรือ HN</label>
        <input id="q" autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder="UIC หรือ HN" className={`${inputClass} max-w-md`} />
      </div>
      <Card>
        {!data ? <Loading /> : data.results.length === 0 ? (
          <Empty>ไม่พบรายการ{query && <> · <Link className="text-brand-600 underline" href="/clients/new">ลงทะเบียนใหม่</Link></>}</Empty>
        ) : (
          <ul className="divide-y divide-slate-100">
            {data.results.map((c) => (
              <li key={c.id}>
                <Link href={`/clients/${c.id}`} className="flex items-center justify-between px-2 py-3 hover:bg-slate-50">
                  <span className="font-semibold text-brand-600">{c.uic}</span>
                  <span className="text-sm text-slate-500">{c.nickname || "-"}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
        {data && pages > 1 && (
          <nav className="mt-4 flex items-center justify-center gap-3 text-sm" aria-label="หน้า">
            <button disabled={page <= 1} onClick={() => setPage(page - 1)} className="rounded-lg px-3 py-1.5 ring-1 ring-slate-300 disabled:opacity-40">ก่อนหน้า</button>
            <span className="text-slate-500">หน้า {page} / {pages}</span>
            <button disabled={page >= pages} onClick={() => setPage(page + 1)} className="rounded-lg px-3 py-1.5 ring-1 ring-slate-300 disabled:opacity-40">ถัดไป</button>
          </nav>
        )}
      </Card>
    </>
  );
}
