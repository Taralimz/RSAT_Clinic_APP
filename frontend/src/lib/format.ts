// Thai Buddhist-era dates and short Thai durations, matching the pages (D89).

const MONTHS = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."];
const ZONE = "Asia/Bangkok";

function parts(value: string | Date) {
  const date = typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value)
    ? new Date(`${value}T00:00:00+07:00`)
    : new Date(value);
  const local = new Intl.DateTimeFormat("en-GB", {
    timeZone: ZONE, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hour12: false,
  }).formatToParts(date);
  const get = (type: string) => Number(local.find((p) => p.type === type)?.value ?? 0);
  return { y: get("year"), m: get("month"), d: get("day"), h: get("hour") % 24, min: get("minute") };
}

const pad = (n: number) => String(n).padStart(2, "0");

/** short: 02/12/2569 · long: 2 ธ.ค. 2569 · datetime: 02/12/2569 14:05 */
export function thdate(value: string | Date | null | undefined, style: "short" | "long" | "datetime" | "time" = "short") {
  if (!value) return "";
  const { y, m, d, h, min } = parts(value);
  const be = y + 543;
  if (style === "long") return `${d} ${MONTHS[m - 1]} ${be}`;
  if (style === "time") return `${pad(h)}:${pad(min)}`;
  const day = `${pad(d)}/${pad(m)}/${be}`;
  return style === "datetime" ? `${day} ${pad(h)}:${pad(min)}` : day;
}

/** How long since a moment: 'ไม่ถึง 1 นาที', '25 นาที', '2 ชม. 5 นาที', '3 วัน'. */
export function waited(value: string | null | undefined, now = Date.now()) {
  if (!value) return "";
  const minutes = Math.floor((now - new Date(value).getTime()) / 60000);
  if (minutes < 1) return "ไม่ถึง 1 นาที";
  if (minutes < 60) return `${minutes} นาที`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours < 24) return rest ? `${hours} ชม. ${rest} นาที` : `${hours} ชม.`;
  return `${Math.floor(hours / 24)} วัน`;
}

export function minutesSince(value: string | null | undefined, now = Date.now()) {
  return value ? (now - new Date(value).getTime()) / 60000 : 0;
}
