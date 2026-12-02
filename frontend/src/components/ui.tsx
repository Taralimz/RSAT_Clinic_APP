"use client";

import { Check, MoreHorizontal } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import type { ButtonHTMLAttributes, ReactNode } from "react";

type Tone = "ok" | "info" | "warn" | "danger" | "muted";

// Same grouping as the pages' badge filter (core/templatetags/ui.py).
const TONE_OF: Record<string, Tone> = Object.fromEntries(
  Object.entries({
    ok: ["done", "completed", "attended", "treatment_started", "confirmed", "notified", "active", "current"],
    info: ["waiting", "scheduled", "pending", "ordered", "in_progress", "sent", "arrived", "draft"],
    warn: ["in_service", "reported", "rescheduled", "lost", "not_notified"],
    danger: ["left", "missed", "refused", "rejected", "cancelled", "positive"],
    muted: ["superseded", "ended", "closed", "inactive"],
  }).flatMap(([tone, codes]) => codes.map((code) => [code, tone as Tone])),
);

const TONE_CLASS: Record<Tone, string> = {
  ok: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  info: "bg-sky-50 text-sky-800 ring-sky-200",
  warn: "bg-amber-50 text-amber-900 ring-amber-200",
  danger: "bg-rose-50 text-rose-800 ring-rose-200",
  muted: "bg-slate-100 text-slate-600 ring-slate-200",
};

export function Badge({ code, label, tone }: { code?: string; label: ReactNode; tone?: Tone }) {
  const t = tone ?? (code ? TONE_OF[code] ?? "muted" : "muted");
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset ${TONE_CLASS[t]}`}>
      {label}
    </span>
  );
}

type Variant = "primary" | "secondary" | "ghost" | "danger" | "success";
const VARIANT: Record<Variant, string> = {
  primary: "bg-brand-600 text-white hover:bg-brand-700 shadow-sm",
  secondary: "bg-white text-brand-700 ring-1 ring-inset ring-brand-600/30 hover:bg-brand-50",
  ghost: "text-slate-700 hover:bg-slate-100",
  danger: "bg-white text-rose-700 ring-1 ring-inset ring-rose-300 hover:bg-rose-50",
  success: "bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm",
};
const SIZE = { sm: "h-9 px-3 text-sm", md: "h-11 px-4 text-[0.95rem]", lg: "h-12 px-5 text-base" };

export function Button({
  variant = "primary", size = "md", className = "", ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: keyof typeof SIZE }) {
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 rounded-xl font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${SIZE[size]} ${VARIANT[variant]} ${className}`}
      {...props}
    />
  );
}

/** A link styled as a button. App routes use client routing; anything else, or
 *  `legacy`, opens the Django page with a normal navigation. */
export function LinkButton({ href, children, variant = "secondary", size = "md", className = "", legacy = false }: {
  href: string; children: ReactNode; variant?: Variant; size?: keyof typeof SIZE; className?: string; legacy?: boolean;
}) {
  const cls = `inline-flex items-center justify-center gap-2 rounded-xl font-semibold transition ${SIZE[size]} ${VARIANT[variant]} ${className}`;
  return !legacy && isAppRoute(href)
    ? <Link href={href} className={cls}>{children}</Link>
    : <a href={href} className={cls}>{children}</a>;
}

/** Routes that live in this app (everything else is a Django page). */
export function isAppRoute(href: string) {
  return /^\/(queue|clients|sessions)(\/|$)/.test(href) || href === "/";
}

export function Card({ title, icon, actions, children, className = "", padded = true }: {
  title?: ReactNode; icon?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; padded?: boolean;
}) {
  return (
    <section className={`rounded-2xl border border-slate-200 bg-white shadow-sm ${padded ? "p-5" : ""} ${className}`}>
      {(title || actions) && (
        <div className={`flex flex-wrap items-center justify-between gap-2 ${padded ? "mb-4" : "px-5 pt-5 pb-3"}`}>
          {title && <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">{icon}{title}</h2>}
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function PageHeader({ title, subtitle, actions, back }: {
  title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; back?: { href: string; label: string };
}) {
  return (
    <div className="mb-6">
      {back && (isAppRoute(back.href)
        ? <Link href={back.href} className="mb-2 inline-block text-sm font-medium text-brand-600 hover:underline">← {back.label}</Link>
        : <a href={back.href} className="mb-2 inline-block text-sm font-medium text-brand-600 hover:underline">← {back.label}</a>)}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-[1.7rem]">{title}</h1>
          {subtitle && <p className="mt-1 text-[0.95rem] text-slate-500">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
    </div>
  );
}

export function Alert({ tone = "info", title, children, action }: {
  tone?: "info" | "error" | "warn" | "ok"; title?: ReactNode; children?: ReactNode; action?: ReactNode;
}) {
  const cls = {
    info: "bg-sky-50 text-sky-900 ring-sky-200",
    error: "bg-rose-50 text-rose-900 ring-rose-200",
    warn: "bg-amber-50 text-amber-900 ring-amber-200",
    ok: "bg-emerald-50 text-emerald-900 ring-emerald-200",
  }[tone];
  return (
    <div role={tone === "error" ? "alert" : "status"} className={`mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-3 text-sm ring-1 ring-inset ${cls}`}>
      <div>
        {title && <p className="font-semibold">{title}</p>}
        {children}
      </div>
      {action}
    </div>
  );
}

export function Empty({ icon, title, children, action }: { icon?: ReactNode; title?: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-4 py-8 text-center">
      {icon && <div className="text-slate-300">{icon}</div>}
      {title && <p className="font-semibold text-slate-700">{title}</p>}
      {children && <p className="text-sm text-slate-500">{children}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="กำลังโหลด">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="h-20 animate-pulse rounded-2xl bg-slate-200/70" />)}
    </div>
  );
}

export function Field({ label, required, hint, error, children }: {
  label: string; required?: boolean; hint?: ReactNode; error?: string[] | string; children: ReactNode;
}) {
  const errors = typeof error === "string" ? [error] : error;
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-semibold text-slate-700">
        {label}{required && <span className="ml-0.5 text-rose-600" aria-hidden>*</span>}
        {required && <span className="sr-only"> (จำเป็น)</span>}
      </span>
      {children}
      {hint && !errors?.length && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
      {errors?.map((e) => <span key={e} className="mt-1 block text-xs font-medium text-rose-700">{e}</span>)}
    </label>
  );
}

export const inputClass =
  "block h-11 w-full rounded-xl border border-slate-300 bg-white px-3 text-[0.95rem] shadow-sm placeholder:text-slate-400 focus:border-brand-500 focus:outline-none focus:ring-4 focus:ring-brand-500/15 aria-[invalid=true]:border-rose-400";

export function Stat({ value, label, tone = "default", href, icon }: {
  value: ReactNode; label: ReactNode; tone?: "default" | "alert" | "good"; href?: string; icon?: ReactNode;
}) {
  const ring = tone === "alert" ? "border-rose-200 bg-rose-50" : tone === "good" ? "border-emerald-200 bg-emerald-50" : "border-slate-200 bg-white";
  const body = (
    <div className={`h-full rounded-2xl border p-4 shadow-sm transition ${ring} ${href ? "hover:border-brand-500 hover:shadow" : ""}`}>
      <div className="flex items-center justify-between text-slate-400">{icon}</div>
      <div className="mt-1 text-3xl font-bold text-slate-900">{value}</div>
      <div className="text-sm text-slate-600">{label}</div>
    </div>
  );
  if (!href) return body;
  return isAppRoute(href) ? <Link href={href}>{body}</Link> : <a href={href}>{body}</a>;
}

/** Progress through a service's steps, such as Pre-test → specimen → results → Post-test. */
export function Stepper({ steps, current, compact = false }: {
  steps: { code: string; label: string }[]; current: string; compact?: boolean;
}) {
  const at = steps.findIndex((s) => s.code === current);
  if (compact) {
    return (
      <div className="flex items-center gap-1" aria-label={`ขั้นที่ ${at + 1} จาก ${steps.length}: ${steps[at]?.label ?? ""}`}>
        {steps.map((s, i) => (
          <span key={s.code} title={s.label}
            className={`h-1.5 flex-1 rounded-full ${i < at ? "bg-emerald-500" : i === at ? "bg-brand-500" : "bg-slate-200"}`} />
        ))}
      </div>
    );
  }
  return (
    <ol className="flex flex-wrap items-center gap-y-2 text-sm">
      {steps.map((s, i) => (
        <li key={s.code} className="flex items-center">
          <span className={`flex items-center gap-2 rounded-full px-3 py-1 ${i === at ? "bg-brand-600 font-semibold text-white" : i < at ? "text-emerald-700" : "text-slate-400"}`}
            aria-current={i === at ? "step" : undefined}>
            <span className={`flex size-5 items-center justify-center rounded-full text-xs ${i === at ? "bg-white/25" : i < at ? "bg-emerald-100" : "bg-slate-100"}`}>
              {i < at ? <Check className="size-3.5" /> : i + 1}
            </span>
            {s.label}
          </span>
          {i < steps.length - 1 && <span className={`mx-1 h-px w-5 ${i < at ? "bg-emerald-300" : "bg-slate-200"}`} />}
        </li>
      ))}
    </ol>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: {
  tabs: { value: T; label: ReactNode; count?: number }[]; value: T; onChange: (v: T) => void;
}) {
  return (
    <div role="tablist" className="mb-4 flex gap-1 overflow-x-auto rounded-xl bg-slate-100 p-1">
      {tabs.map((t) => (
        <button key={t.value} role="tab" aria-selected={value === t.value} onClick={() => onChange(t.value)}
          className={`flex min-h-10 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 text-sm font-semibold transition ${value === t.value ? "bg-white text-brand-700 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}>
          {t.label}
          {t.count !== undefined && <span className={`rounded-full px-1.5 text-xs ${value === t.value ? "bg-brand-100 text-brand-700" : "bg-white text-slate-500"}`}>{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

/** A small "⋯" menu for less common actions. */
export function Menu({ label = "ตัวเลือกเพิ่มเติม", items }: {
  label?: string; items: { label: string; onSelect: () => void; danger?: boolean }[];
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div ref={ref} className="relative">
      <button aria-label={label} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}
        className="flex size-9 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100">
        <MoreHorizontal className="size-5" />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-30 mt-1 min-w-48 overflow-hidden rounded-xl border border-slate-200 bg-white py-1 shadow-lg">
          {items.map((item) => (
            <button key={item.label} role="menuitem" onClick={() => { setOpen(false); item.onSelect(); }}
              className={`block w-full px-4 py-2.5 text-left text-sm hover:bg-slate-50 ${item.danger ? "text-rose-700" : "text-slate-700"}`}>
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
