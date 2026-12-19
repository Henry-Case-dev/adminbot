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
  /** Adminbot adaptation: total character width (responsive container fit). */
  cols?: number;
  /** Adminbot adaptation: include the technical "intervals → columns" line
      in the main view (false shows it only in details/aria). */
  technical?: boolean;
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

export default function uptimeBar({ buckets, label = "Сервис", cols: colsOpt, technical = true }: Partial<UptimeBarOptions> = {}): Frame {
  const { rows } = meta;
  const cols = Math.max(24, Math.min(meta.cols, Math.round(Number(colsOpt) || meta.cols)));
  const list = Array.isArray(buckets) ? buckets : [];
  // Aggregate ALL real buckets into at most `cols` columns (never silently
  // drop older buckets and relabel the remainder as the whole window).
  const barCols = list.length ? Math.min(cols, list.length) : 0;
  const states = list.map((b) => bucketState(b && b.status));
  let up = 0, down = 0, degraded = 0, unknown = 0;
  for (const st of states) {
    if (st === 2) up++;
    else if (st === 1) degraded++;
    else if (st === 0) down++;
    else unknown++;
  }
  const known = up + down + degraded;
  const pct = known ? ((up + degraded * 0.5) / known) * 100 : null;
  const pctText = pct == null ? "—" : pct.toFixed(1) + "%";
  let bar = "";
  for (let col = 0; col < barCols; col++) {
    const from = Math.floor((col * states.length) / barCols);
    const to = Math.max(from + 1, Math.floor(((col + 1) * states.length) / barCols));
    let hasUp = false, hasDown = false, hasDeg = false, hasKnown = false;
    for (let i = from; i < to && i < states.length; i++) {
      const st = states[i];
      if (st === 2) { hasUp = true; hasKnown = true; }
      else if (st === 1) { hasDeg = true; hasKnown = true; }
      else if (st === 0) { hasDown = true; hasKnown = true; }
    }
    if (hasDown) bar += BAR[0];
    else if (hasDeg && !hasUp) bar += BAR[1];
    else if (hasKnown) bar += BAR[2];
    else bar += UNKNOWN;
  }
  const first = fmtTime(list.length ? list[0].ts : undefined);
  const last = fmtTime(list.length ? list[list.length - 1].ts : undefined);
  const period = first && last ? `${first} — ${last}` : (list.length ? `${list.length} интервалов` : "нет истории");
  const line = (s: string) => {
    const t = String(s);
    return t.length > cols ? t.slice(0, cols) : t.padEnd(cols);
  };
  const fit = (variants: string[]) => {
    for (const v of variants) if (v.length <= cols) return v;
    return variants[variants.length - 1].slice(0, cols);
  };
  const lbl = String(label || "Доступность");
  const head = fit([
    `${lbl}: ${pctText}`,
    `${lbl.slice(0, Math.max(4, cols - pctText.length - 2))}: ${pctText}`,
    `Доступность: ${pctText}`,
    `Дост.: ${pctText}`,
  ]);
  const periodLine = fit([
    `период: ${period}`,
    period,
    `${first}—${last}`,
    "период: —",
  ]);
  const countsLine = fit([
    `известно: ${known} · неизвестно: ${unknown}`,
    `изв. ${known} · неизв. ${unknown}`,
    `изв.${known} · ?${unknown}`,
  ]);
  const totalLine = fit([
    list.length > barCols
      ? `интервалов ${list.length} → колонок ${barCols}`
      : `интервалов: ${list.length}`,
    list.length > barCols
      ? `${list.length} инт. → ${barCols} кол.`
      : `интервалов: ${list.length}`,
    `${list.length}/${barCols}`,
  ]);
  const lines: string[] = [
    line(head),
    line(periodLine),
    line(bar + " ".repeat(Math.max(0, cols - bar.length))),
    line(countsLine),
  ];
  if (technical) lines.push(line(totalLine));
  while (lines.length < rows) lines.push(" ".repeat(cols));
  return () => lines.slice(0, rows).join("\n");
}
