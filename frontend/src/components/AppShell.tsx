"use client";

import {
  BarChart3, CalendarClock, ClipboardList, FlaskConical, Home, LayoutDashboard, LogOut, Menu as MenuIcon,
  Search, Send, Settings, ShieldCheck, Stethoscope, UserPlus, Users, X, CalendarCheck2,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import useSWR from "swr";

import { FeedbackProvider } from "@/components/feedback";
import { Button, Loading } from "@/components/ui";
import { fetcher, post, signOut } from "@/lib/api";
import type { ClientRow, Me, Page } from "@/lib/types";

type NavItem = { href: string; label: string; icon: ReactNode; legacy?: boolean };
type NavGroup = { title: string; items: NavItem[] };

const icon = (C: typeof Home) => <C className="size-5 shrink-0" aria-hidden />;

/** The menu follows the same permission flags as the pages. Screens not moved yet
 *  open the Django page (legacy) on the same site. */
function navGroups(me: Me): NavGroup[] {
  const m = me.menu;
  const work: NavItem[] = [{ href: "/", label: "งานวันนี้", icon: icon(Home) }];
  if (m.queue) work.push({ href: "/queue", label: "กระดานคิว", icon: icon(ClipboardList) });
  if (m.clients) work.push({ href: "/clients", label: "ผู้รับบริการ", icon: icon(Users) });
  if (m.register) work.push({ href: "/clients/new", label: "ลงทะเบียน", icon: icon(UserPlus) });
  if (m.queue) work.push({ href: "/sessions", label: "รอบบริการ", icon: icon(CalendarCheck2) });

  const services: NavItem[] = m.modules.map((mod) => ({ href: `/services/${mod.code}/`, label: mod.name, icon: icon(Stethoscope), legacy: true }));
  if (m.lab) services.push({ href: "/lab/", label: "งาน Lab", icon: icon(FlaskConical), legacy: true });

  const follow: NavItem[] = [];
  if (m.appointments) follow.push({ href: "/appointments/", label: "นัดหมาย", icon: icon(CalendarClock), legacy: true });
  if (m.referrals) follow.push({ href: "/referrals/", label: "ส่งต่อ", icon: icon(Send), legacy: true });

  const data: NavItem[] = [];
  if (m.dashboard) data.push({ href: "/reports/today/", label: "ภาพรวมวันนี้", icon: icon(LayoutDashboard), legacy: true });
  if (m.reports) data.push({ href: "/reports/", label: "รายงาน", icon: icon(BarChart3), legacy: true });

  const admin: NavItem[] = [];
  if (m.staff) admin.push({ href: "/staff/", label: "เจ้าหน้าที่", icon: icon(Users), legacy: true });
  if (m.audit) admin.push({ href: "/audit/", label: "Audit log", icon: icon(ShieldCheck), legacy: true });
  if (m.facilities) admin.push({ href: "/settings/facilities/", label: "ตั้งค่าสาขา", icon: icon(Settings), legacy: true });
  if (m.sites) admin.push({ href: "/settings/tests/", label: "ตั้งค่าระบบ", icon: icon(Settings), legacy: true });

  return [
    { title: "งานบริการ", items: work },
    { title: "บริการ", items: services },
    { title: "ติดตาม", items: follow },
    { title: "ข้อมูล", items: data },
    { title: "ผู้ดูแล", items: admin },
  ].filter((g) => g.items.length);
}

function isActive(pathname: string, href: string) {
  if (href === "/") return pathname === "/";
  if (href === "/clients") return pathname === "/clients" || /^\/clients\/\d+/.test(pathname);
  return pathname === href || pathname.startsWith(`${href}/`);
}

function NavLink({ item, pathname, onNavigate }: { item: NavItem; pathname: string; onNavigate?: () => void }) {
  const active = !item.legacy && isActive(pathname, item.href);
  const cls = `flex items-center gap-3 rounded-xl px-3 py-2.5 text-[0.95rem] transition ${active ? "bg-brand-600 font-semibold text-white shadow-sm" : "text-slate-700 hover:bg-slate-100"}`;
  return item.legacy
    ? <a href={item.href} className={cls} onClick={onNavigate}>{item.icon}<span className="truncate">{item.label}</span></a>
    : <Link href={item.href} className={cls} aria-current={active ? "page" : undefined} onClick={onNavigate}>{item.icon}<span className="truncate">{item.label}</span></Link>;
}

function Sidebar({ groups, pathname, onNavigate }: { groups: NavGroup[]; pathname: string; onNavigate?: () => void }) {
  return (
    <nav aria-label="เมนูหลัก" className="space-y-5">
      {groups.map((g) => (
        <div key={g.title}>
          <p className="mb-1 px-3 text-xs font-semibold uppercase tracking-wide text-slate-400">{g.title}</p>
          <div className="space-y-0.5">
            {g.items.map((item) => <NavLink key={item.href} item={item} pathname={pathname} onNavigate={onNavigate} />)}
          </div>
        </div>
      ))}
    </nav>
  );
}

/** Find a client by UIC or HN from anywhere. Press / to focus. */
function GlobalSearch() {
  const router = useRouter();
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const id = setTimeout(() => setQuery(text.trim()), 250);
    return () => clearTimeout(id);
  }, [text]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && /INPUT|TEXTAREA|SELECT/.test(e.target.tagName);
      if (e.key === "/" && !typing) { e.preventDefault(); input.current?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const { data } = useSWR<Page<ClientRow>>(query.length >= 2 ? `clients/?q=${encodeURIComponent(query)}` : null, fetcher);
  const results = data?.results.slice(0, 6) ?? [];

  const go = (id: number) => { setOpen(false); setText(""); router.push(`/clients/${id}`); };

  return (
    <div className="relative w-full max-w-md">
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-white/70" aria-hidden />
      <label htmlFor="global-search" className="sr-only">ค้นหาผู้รับบริการด้วย UIC หรือ HN</label>
      <input
        ref={input} id="global-search" value={text} autoComplete="off"
        onChange={(e) => { setText(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => { if (e.key === "Enter" && results[0]) go(results[0].id); }}
        placeholder="ค้นหา UIC หรือ HN  (กด /)"
        className="h-10 w-full rounded-xl border border-white/20 bg-white/10 pl-9 pr-3 text-sm text-white placeholder:text-white/60 focus:bg-white focus:text-slate-900 focus:placeholder:text-slate-400 focus:outline-none"
      />
      {open && query.length >= 2 && (
        <div className="absolute z-40 mt-2 w-full overflow-hidden rounded-xl border border-slate-200 bg-white text-slate-800 shadow-xl">
          {results.length === 0 ? (
            <p className="px-4 py-3 text-sm text-slate-500">ไม่พบ · <Link href="/clients/new" className="font-semibold text-brand-600">ลงทะเบียนใหม่</Link></p>
          ) : results.map((c) => (
            <button key={c.id} onMouseDown={(e) => e.preventDefault()} onClick={() => go(c.id)}
              className="flex w-full items-center justify-between px-4 py-2.5 text-left hover:bg-brand-50">
              <span className="font-semibold text-brand-700">{c.uic}</span>
              <span className="text-sm text-slate-500">{c.nickname}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function SitePicker({ me, onPicked }: { me: Me; onPicked: () => void }) {
  return (
    <div className="mx-auto mt-16 max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h1 className="text-xl font-bold">เลือกสาขาที่ทำงานวันนี้</h1>
      <p className="mt-1 text-sm text-slate-500">ข้อมูลที่เห็นและบันทึกจะเป็นของสาขาที่เลือกเท่านั้น</p>
      <div className="mt-4 grid gap-2">
        {me.sites.map((s) => (
          <Button key={s.id} variant="secondary" size="lg" onClick={async () => { await post("me/site/", { site: s.id }); onPicked(); }}>
            {s.name}
          </Button>
        ))}
      </div>
    </div>
  );
}

/** Bottom bar on phones: the four most used places and the full menu. */
function BottomBar({ me, pathname, onMenu }: { me: Me; pathname: string; onMenu: () => void }) {
  const items = [
    { href: "/", label: "วันนี้", icon: Home, show: true },
    { href: "/queue", label: "คิว", icon: ClipboardList, show: me.menu.queue },
    { href: "/clients", label: "ค้นหา", icon: Search, show: me.menu.clients },
    { href: "/clients/new", label: "ลงทะเบียน", icon: UserPlus, show: me.menu.register },
  ].filter((i) => i.show);
  return (
    <nav aria-label="เมนูลัด" className="fixed inset-x-0 bottom-0 z-30 border-t border-slate-200 bg-white/95 backdrop-blur md:hidden">
      <div className="grid" style={{ gridTemplateColumns: `repeat(${items.length + 1}, minmax(0, 1fr))` }}>
        {items.map(({ href, label, icon: I }) => {
          const active = href === "/clients" ? pathname === "/clients" : isActive(pathname, href);
          return (
            <Link key={href} href={href} aria-current={active ? "page" : undefined}
              className={`flex flex-col items-center gap-0.5 py-2 text-xs ${active ? "font-semibold text-brand-600" : "text-slate-500"}`}>
              <I className="size-5" aria-hidden />{label}
            </Link>
          );
        })}
        <button onClick={onMenu} className="flex flex-col items-center gap-0.5 py-2 text-xs text-slate-500">
          <MenuIcon className="size-5" aria-hidden />เมนู
        </button>
      </div>
    </nav>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { data: me, mutate } = useSWR<Me>("me/", fetcher);
  const [drawer, setDrawer] = useState(false);
  const groups = me ? navGroups(me) : [];

  return (
    <FeedbackProvider>
      <div className="min-h-screen pb-20 md:pb-0">
        <div className="bg-amber-50 px-4 py-1 text-center text-xs text-amber-900 print:hidden">
          หน้าตาใหม่ (ทดลอง) · ใช้ข้อมูลสมมติเท่านั้น
          {me?.dev_skip_2fa && <strong> · กำลังข้าม 2FA (เฉพาะเครื่องพัฒนา)</strong>}
          {" · "}<a className="underline" href="/queue/">ใช้หน้าเดิม</a>
        </div>
        <header className="sticky top-0 z-20 bg-brand-600 text-white shadow print:hidden">
          <div className="flex items-center gap-3 px-4 py-2.5">
            <Link href="/" className="shrink-0 text-lg font-bold">
              RSAT Clinic<span className="ml-2 hidden text-sm font-normal opacity-80 lg:inline">ระบบคลินิกฟ้าสีรุ้ง</span>
            </Link>
            <div className="hidden flex-1 justify-center md:flex">{me?.site && <GlobalSearch />}</div>
            <div className="ml-auto flex items-center gap-2">
              {me?.site && <span className="hidden rounded-full bg-white/15 px-3 py-1 text-sm sm:inline"><span className="sr-only">สาขาที่กำลังทำงาน: </span>{me.site.name}</span>}
              {me && <span className="hidden text-sm lg:inline">{me.username}</span>}
              {me && (
                <button onClick={signOut} className="flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm ring-1 ring-white/40 hover:bg-white/10">
                  <LogOut className="size-4" aria-hidden /><span className="hidden sm:inline">ออกจากระบบ</span>
                </button>
              )}
            </div>
          </div>
          <div className="rainbow h-1" />
        </header>

        <div className="flex">
          {me?.site && (
            <aside className="sticky top-[57px] hidden h-[calc(100vh-57px)] w-60 shrink-0 overflow-y-auto border-r border-slate-200 bg-white p-3 md:block print:hidden">
              <Sidebar groups={groups} pathname={pathname} />
            </aside>
          )}
          <main className="min-w-0 flex-1 px-4 py-6 lg:px-8">
            {!me ? <Loading /> : !me.site ? <SitePicker me={me} onPicked={() => mutate()} /> : children}
          </main>
        </div>

        {me?.site && <BottomBar me={me} pathname={pathname} onMenu={() => setDrawer(true)} />}
        {drawer && me && (
          <div className="fixed inset-0 z-40 bg-slate-900/40 md:hidden" onClick={() => setDrawer(false)}>
            <div className="absolute inset-y-0 right-0 w-72 overflow-y-auto bg-white p-4 shadow-xl" onClick={(e) => e.stopPropagation()}>
              <div className="mb-4 flex items-center justify-between">
                <div>
                  <p className="font-semibold">{me.username}</p>
                  <p className="text-sm text-slate-500">{me.site?.name}</p>
                </div>
                <button aria-label="ปิดเมนู" onClick={() => setDrawer(false)} className="rounded-lg p-2 hover:bg-slate-100"><X className="size-5" /></button>
              </div>
              <Sidebar groups={groups} pathname={pathname} onNavigate={() => setDrawer(false)} />
            </div>
          </div>
        )}
      </div>
    </FeedbackProvider>
  );
}
