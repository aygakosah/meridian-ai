import type { InvoiceStatus } from "./types";

export const SITES: Record<string, string> = { LDS: "Leeds", DAV: "Daventry", BRS: "Bristol" };

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const DAY_YEAR = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const MOMENT = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Europe/London",
});
const POUNDS = new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" });

const readable = (iso: string) => !Number.isNaN(Date.parse(iso));

const HALF_YEAR_MS = 183 * 24 * 3600 * 1000;

/** "30 Dec". The year is added only when the date is so far away that it could be misread. */
export function day(iso: string | null, now = Date.now()): string {
  if (!iso) return "–";
  if (!readable(iso)) return iso;
  const d = new Date(iso);
  return (Math.abs(d.getTime() - now) < HALF_YEAR_MS ? DAY : DAY_YEAR).format(d);
}

/** The model writes 2026-12-30. People read 30 Dec. */
export const plainDates = (text: string) => text.replace(/\b\d{4}-\d{2}-\d{2}\b/g, (d) => day(d));

export const moment = (iso: string) => (readable(iso) ? MOMENT.format(new Date(iso)) : iso);

export const pounds = (n: string | number | null) => (n === null ? "–" : POUNDS.format(Number(n)));

/** "72.0" from the reader is 72 on the page. */
export const quantity = (n: string | null) => (n === null ? "–" : String(Number(n)));

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** Local date as YYYY-MM-DD, moved by some days. For date inputs. */
export function dateInput(plusDays = 0, from = new Date()): string {
  const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + plusDays);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

export const INVOICE_STATUS: Record<InvoiceStatus, string> = {
  exception: "Needs sorting out",
  awaiting_approval: "Waiting for approval",
  on_hold: "On hold",
  ready_to_post: "Approved, being posted",
  posted: "Posted",
  rejected: "Rejected",
};

export const ROLES: Record<string, string> = {
  site_manager: "the site manager",
  financial_controller: "the Financial Controller",
  cfo: "the CFO",
};

export const words = (code: string) => code.replaceAll("_", " ");

const TOOLS: Record<string, string> = {
  get_order: "One order",
  list_at_risk_orders: "Orders at risk",
  get_delivery_performance: "Delivery performance",
  query_erp: "Database query",
};

/** One look-up in words, so the reader can check which site and dates the answer is about. */
export function lookUp(tool: string, raw: unknown): { title: string; facts: string[]; sql?: string } {
  let args: Record<string, unknown> = {};
  try {
    args = (typeof raw === "string" ? JSON.parse(raw) : raw) as Record<string, unknown>;
  } catch {
    return { title: TOOLS[tool] ?? words(tool), facts: [String(raw)] };
  }
  const facts: string[] = [];
  let sql: string | undefined;
  for (const [key, value] of Object.entries(args ?? {})) {
    if (value === null || value === "") continue;
    if (key === "sql") sql = String(value);
    else if (key === "start_date") facts.push(`from ${day(String(value))}`);
    else if (key === "end_date") facts.push(`to ${day(String(value))}`);
    else if (key === "site") facts.push(SITES[String(value)] ?? String(value));
    else if (key === "group_by") facts.push(`by ${words(String(value))}`);
    else if (key === "order_id") facts.push(String(value));
    else if (key === "days_ahead") facts.push(`next ${plural(Number(value), "day")}`);
    else facts.push(`${words(key)}: ${String(value)}`);
  }
  return { title: TOOLS[tool] ?? words(tool), facts, sql };
}

/** Split "text [S1][S5]." into text and source marks, so marks can link to their source. */
export function withSources(answer: string): (string | { source: string })[] {
  return answer
    .split(/(\[S\d+\])/)
    .filter(Boolean)
    .map((part) => (/^\[S\d+\]$/.test(part) ? { source: part.slice(1, -1) } : part));
}
