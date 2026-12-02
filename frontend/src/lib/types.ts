// Shapes of the /api/v1/ answers (docs/api.md).

export type Site = { id: number; code: string; name: string };
export type Module = { code: string; name: string };
export type Option = { code: string; label: string };

export type Me = {
  username: string;
  full_name: string;
  dev_skip_2fa: boolean;
  site: Site | null;
  sites: Site[];
  menu: {
    clients: boolean; register: boolean; queue: boolean; lab: boolean; referrals: boolean;
    appointments: boolean; reports: boolean; dashboard: boolean; audit: boolean;
    facilities: boolean; staff: boolean; sites: boolean; settings: boolean; modules: Module[];
  };
};

export type QueueEntry = {
  visit: number; client: number; uic: string; nickname: string; entered_at: string;
  record: number | null; next_step: string | null; next_label: string;
  step: string; step_label: string; steps: { code: string; label: string }[];
  link: { label: string; url: string } | null; can_finish: boolean;
};
export type QueueColumn = { key: string; title: string; group: string; entries: QueueEntry[] };
export type ServicePoint = { id: number; label: string; kind: string; unfinished: number; on_duty: number; mine: boolean; opened_at: string };
export type Queue = {
  point: number | null;
  points: ServicePoint[];
  carried_over: number;
  stale_sessions: { id: number; label: string }[];
  modules: Module[];
  columns: QueueColumn[];
};

export type ClientRow = { id: number; uic: string; nickname: string };
export type Page<T> = { count: number; next: string | null; previous: string | null; results: T[] };

type Status = { code: string; label: string };
export type Profile = {
  client: { id: number; uic: string; nickname: string };
  insurance: { label: string; code: string; can_edit: boolean; choices: Option[] };
  identifiers: { code: string; label: string; recorded: boolean }[];
  can_edit_identifiers: boolean;
  alerts: { text: string; url: string }[];
  unfinished: ({ id: number } & Status) | null;
  addable_modules: Module[];
  services_today: {
    record: number; module: Module; code: string; label: string;
    step: string; step_label: string; steps: { code: string; label: string }[];
    link: { label: string; url: string } | null;
  }[];
  sections: { module: Module; lines: { label: string; value: string | number }[]; links: { label: string; url: string }[] }[];
  episodes: ({ id: number; module: string; started_on: string; ended_on: string | null; end_reason: string } & Status)[];
  timeline: { at: string; title: string; detail: string; url: string }[];
  appointments: ({ id: number; due_date: string; type: string; module: string } & Status)[] | null;
  referrals: ({ id: number; reason: string; destination: string } & Status)[] | null;
  can_refer: boolean;
  start_visit: { sessions: { id: number; label: string }[]; default_session: number | null; sources: Option[]; modules: Module[] } | null;
};

export type Duty = { user: number; username: string; started_at: string; ended_at: string | null };
export type Sessions = {
  sessions: { id: number; label: string; kind: string; location_name: string; opened_at: string; unfinished: number; staff: Duty[] }[];
  stale_sessions: { id: number; label: string }[];
  kinds: Option[];
  staff_candidates: { id: number; username: string }[];
};
export type SessionSummary = {
  session: { id: number; label: string; open: boolean };
  counts: { label: string; count: number }[];
  blocking: ({ visit: number; client: number; uic: string } & Status)[];
  waiting_results: number;
  staff: Duty[];
};
