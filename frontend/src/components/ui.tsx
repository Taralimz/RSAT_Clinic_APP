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
  warn: "bg-amber-50 text-amber-800 ring-amber-200",
  danger: "bg-rose-50 text-rose-800 ring-rose-200",
  muted: "bg-slate-100 text-slate-600 ring-slate-200",
};

export function Badge({ code, label, tone }: { code?: string; label: ReactNode; tone?: Tone }) {
  const t = tone ?? (code ? TONE_OF[code] ?? "muted" : "muted");
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset ${TONE_CLASS[t]}`}>
      {label}
    </span>
  );
}

type Variant = "primary" | "secondary" | "ghost" | "danger" | "success";
const VARIANT: Record<Variant, string> = {
  primary: "bg-brand-600 text-white hover:bg-brand-700 shadow-sm",
  secondary: "bg-white text-brand-600 ring-1 ring-inset ring-brand-600/40 hover:bg-brand-50",
  ghost: "text-slate-700 hover:bg-slate-100",
  danger: "bg-white text-rose-700 ring-1 ring-inset ring-rose-300 hover:bg-rose-50",
  success: "bg-emerald-700 text-white hover:bg-emerald-800 shadow-sm",
};

export function Button({
  variant = "primary", size = "md", className = "", ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" }) {
  const sizing = size === "sm" ? "h-8 px-3 text-sm" : "h-10 px-4 text-[0.95rem]";
  return (
    <button
      className={`inline-flex items-center justify-center gap-1.5 rounded-lg font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${sizing} ${VARIANT[variant]} ${className}`}
      {...props}
    />
  );
}

export function LinkButton({ href, children, variant = "secondary", size = "md" }: {
  href: string; children: ReactNode; variant?: Variant; size?: "sm" | "md";
}) {
  const sizing = size === "sm" ? "h-8 px-3 text-sm" : "h-10 px-4 text-[0.95rem]";
  return (
    <a href={href} className={`inline-flex items-center justify-center gap-1.5 rounded-lg font-semibold transition ${sizing} ${VARIANT[variant]}`}>
      {children}
    </a>
  );
}

export function Card({ title, actions, children, className = "" }: {
  title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`rounded-2xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-lg font-semibold text-slate-900">{title}</h2>}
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
      {back && <a href={back.href} className="mb-2 inline-block text-sm text-brand-600 hover:underline">← {back.label}</a>}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
    </div>
  );
}

export function Alert({ tone = "info", children }: { tone?: "info" | "error" | "warn" | "ok"; children: ReactNode }) {
  const cls = {
    info: "bg-sky-50 text-sky-900 ring-sky-200",
    error: "bg-rose-50 text-rose-900 ring-rose-200",
    warn: "bg-amber-50 text-amber-900 ring-amber-200",
    ok: "bg-emerald-50 text-emerald-900 ring-emerald-200",
  }[tone];
  return (
    <div role={tone === "error" ? "alert" : "status"} className={`mb-4 rounded-xl px-4 py-3 text-sm ring-1 ring-inset ${cls}`}>
      {children}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-6 text-center text-sm text-slate-500">{children}</p>;
}

export function Loading() {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="กำลังโหลด">
      {[0, 1, 2].map((i) => <div key={i} className="h-16 animate-pulse rounded-2xl bg-slate-200/70" />)}
    </div>
  );
}

export function Field({ label, hint, error, children }: {
  label: string; hint?: string; error?: string[]; children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-semibold text-slate-700">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
      {error?.map((e) => <span key={e} className="mt-1 block text-xs text-rose-700">{e}</span>)}
    </label>
  );
}

export const inputClass =
  "block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-[0.95rem] shadow-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/30";
