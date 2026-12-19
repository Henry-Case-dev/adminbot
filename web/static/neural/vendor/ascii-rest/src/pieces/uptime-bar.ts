import type { Frame, Meta } from "../types";

/*
 * uptime-bar: original ascii.rest 60-column discrete availability bars
 * (up=▌, degraded=▖, down=▁) from bas3line/ascii @ 5f46144..., MIT.
 * Adminbot adaptation: the demo random 60-day generator is replaced by real
 * /api/status uptime buckets (ts + status). Unknown/missing slots are left
 * blank and counted explicitly; percentages use only real known slots.
 */
export interface UptimeBarOptions {
  [key: string]: unknown;
  /** Adminbot adaptation: real status history buckets. */
  buckets?: { ts?: string | number; status?: string }[];
  label?: string;
}

export const meta = {
  name: "uptime bar",
  category: "data",
  note: "60-column availability bars from real status history",
  cols: 64,
  rows: 15,
  fps: 0,
  options: { label: "Сервис" },
} satisfies Meta<UptimeBarOptions>;

const DAYS = 60;
const BAR = ["▁", "▖", "▌"];
const UNKNOWN = " ";

function bucketState(status: unknown): number | null {
  const s = String(status || "").toLowerCase();
  if (s === "up" || s === "ok" || s === "running") return 2;
  if (s === "degraded" || s === "warning") return 1;
  if (s === "down" || s === "fail" || s === "failed" || s === "error") return 0;
  return null;
}

function fmtTime(ts: string | number | undefined): string {
  if (ts == null || ts === "") return "";
  const d = new Date(ts);
  if (isNaN(d.getTime())) return "";
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const hh = String(d.getHours()).padStart(2, "0");
  const mi = String(d.getMinutes()).padStart(2, "0");
  return `${dd}.${mm} ${hh}:${mi}`;
}

export default function uptimeBar({ buckets, label = "Сервис" }: Partial<UptimeBarOptions> = {}): Frame {
  const { cols, rows } = meta;
  const list = Array.isArray(buckets) ? buckets : [];
  const slice = list.slice(-DAYS);
  const states = slice.map((b) => bucketState(b && b.status));
  const pad60 = new Array(DAYS - states.length).fill(null).concat(states);
  let up = 0, down = 0, degraded = 0, unknown = 0, bar = "";
  for (let i = 0; i < pad60.length; i++) {
    const st = pad60[i];
    if (st === 2) { up++; bar += BAR[2]; }
    else if (st === 1) { degraded++; bar += BAR[1]; }
    else if (st === 0) { down++; bar += BAR[0]; }
    else {
      if (i >= DAYS - states.length) unknown++;
      bar += UNKNOWN;
    }
  }
  const known = up + down + degraded;
  const pct = known ? ((up + degraded * 0.5) / known) * 100 : null;
  const pctText = pct == null ? "—" : pct.toFixed(1) + "%";
  const first = fmtTime(slice.length ? slice[0].ts : undefined);
  const last = fmtTime(slice.length ? slice[slice.length - 1].ts : undefined);
  const period = first && last ? `${first} — ${last}` : (slice.length ? `${slice.length} интервалов` : "нет истории");
  const lines: string[] = [];
  const line = (s: string) => (s.length > cols ? s.slice(0, cols) : s.padEnd(cols));
  lines.push(line(`${String(label).slice(0, 28)}: доступность ${pctText}` +
    (unknown ? ` · неизвестно ${unknown}` : "")));
  lines.push(line(`недавние ${Math.min(DAYS, slice.length)} из ${slice.length} интервалов`));
  lines.push(line(bar));
  lines.push(line(`${period}`));
  lines.push(line(`интервалов: ${known} известно, ${unknown} без данных`));
  while (lines.length < rows) lines.push(" ".repeat(cols));
  return () => lines.join("\n");
}
