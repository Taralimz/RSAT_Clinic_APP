"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import useSWR from "swr";

import { Button, Loading } from "@/components/ui";
import { fetcher, post, signOut } from "@/lib/api";
import type { Me } from "@/lib/types";

type NavItem = { href: string; label: string; legacy?: boolean };

/** The menu follows the same permission flags as the pages. Pages not moved yet
 *  open the Django version (legacy) on the same site. */
function navItems(me: Me): NavItem[] {
  const m = me.menu;
  const items: NavItem[] = [];
  if (m.queue) items.push({ href: "/queue", label: "กระดานคิว" });
  if (m.clients) items.push({ href: "/clients", label: "ผู้รับบริการ" });
  if (m.register) items.push({ href: "/clients/new", label: "ลงทะเบียน" });
  if (m.queue) items.push({ href: "/sessions", label: "รอบบริการ" });
  for (const mod of m.modules) items.push({ href: `/services/${mod.code}/`, label: mod.name, legacy: true });
  if (m.lab) items.push({ href: "/lab/", label: "งาน Lab", legacy: true });
  if (m.appointments) items.push({ href: "/appointments/", label: "นัดหมาย", legacy: true });
  if (m.referrals) items.push({ href: "/referrals/", label: "ส่งต่อ", legacy: true });
  if (m.dashboard) items.push({ href: "/reports/today/", label: "ภาพรวมวันนี้", legacy: true });
  if (m.reports) items.push({ href: "/reports/", label: "รายงาน", legacy: true });
  return items;
}

function SitePicker({ me, onPicked }: { me: Me; onPicked: () => void }) {
  return (
    <div className="mx-auto mt-16 max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h1 className="text-xl font-bold">เลือกสาขาที่ทำงานวันนี้</h1>
      <p className="mt-1 text-sm text-slate-500">ข้อมูลที่เห็นและบันทึกจะเป็นของสาขาที่เลือกเท่านั้น</p>
      <div className="mt-4 grid gap-2">
        {me.sites.map((s) => (
          <Button key={s.id} variant="secondary" onClick={async () => { await post("me/site/", { site: s.id }); onPicked(); }}>
            {s.name}
          </Button>
        ))}
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { data: me, mutate } = useSWR<Me>("me/", fetcher);

  return (
    <div className="min-h-screen">
      <div className="bg-amber-50 px-4 py-1 text-center text-xs text-amber-900 no-print">
        หน้าตาใหม่ (ทดลอง) · ระบบทดลองใช้ข้อมูลสมมติเท่านั้น · <a className="underline" href="/queue/">ใช้หน้าเดิม</a>
      </div>
      <header className="bg-brand-600 text-white no-print">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-3 px-4 py-3">
          <Link href="/queue" className="mr-auto text-lg font-bold">
            RSAT Clinic <span className="ml-1 text-sm font-normal opacity-80">ระบบคลินิกฟ้าสีรุ้ง</span>
          </Link>
          {me?.site && (
            <span className="rounded-full bg-white/15 px-3 py-1 text-sm">
              <span className="sr-only">สาขาที่กำลังทำงาน: </span>{me.site.name}
            </span>
          )}
          {me && <span className="text-sm">{me.username}</span>}
          {me && (
            <button onClick={signOut} className="rounded-lg px-3 py-1.5 text-sm ring-1 ring-white/50 hover:bg-white/10">
              ออกจากระบบ
            </button>
          )}
        </div>
        <div className="rainbow h-1" />
      </header>
      {me?.site && (
        <nav aria-label="เมนูหลัก" className="border-b border-slate-200 bg-white no-print">
          <div className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-2">
            {navItems(me).map((item) => {
              const active = !item.legacy && (pathname === item.href || (item.href !== "/clients" && pathname.startsWith(`${item.href}/`)) || (item.href === "/clients" && /^\/clients\/\d+/.test(pathname)));
              const cls = `whitespace-nowrap border-b-[3px] px-3 py-3 text-sm ${active ? "border-brand-600 font-semibold text-brand-600" : "border-transparent text-slate-700 hover:bg-brand-50"}`;
              return item.legacy
                ? <a key={item.href} href={item.href} className={cls}>{item.label}</a>
                : <Link key={item.href} href={item.href} className={cls} aria-current={active ? "page" : undefined}>{item.label}</Link>;
            })}
          </div>
        </nav>
      )}
      <main className="mx-auto max-w-7xl px-4 py-6">
        {!me ? <Loading /> : !me.site ? <SitePicker me={me} onPicked={() => mutate()} /> : children}
      </main>
    </div>
  );
}
