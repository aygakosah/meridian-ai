import { token } from "./auth";
import { config, type Service } from "./config";
import type {
  Approval,
  Columns,
  CustomerNote,
  Delivery,
  DocsAnswer,
  ImportCheck,
  Imported,
  ImportKind,
  Invoice,
  InvoiceDetail,
  OpsAnswer,
  Plan,
} from "./types";
import { workspace } from "./workspace";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const WAKE_LIMIT_MS = 90_000;
const STAYS_AWAKE_MS = 4 * 60_000; // the services switch themselves off after five quiet minutes

/** The services that can answer from imported orders too. */
const HAS_IMPORTED = new Set<Service>(["late", "ops"]);

const base = (s: Service) => config?.apis[s].url ?? `/api/${s}`;
const awake = new Map<Service, { until: number; ready: Promise<void> }>();

/** The services sleep when nobody uses them. Wait for one to start before sending it real work. */
export function wake(service: Service): Promise<void> {
  const known = awake.get(service);
  if (known && known.until > Date.now()) return known.ready;
  const ready = knock(service).catch((err: unknown) => {
    awake.delete(service);
    throw err;
  });
  awake.set(service, { until: Date.now() + STAYS_AWAKE_MS, ready });
  return ready;
}

async function knock(service: Service): Promise<void> {
  const giveUp = Date.now() + WAKE_LIMIT_MS;
  while (Date.now() < giveUp) {
    try {
      const reply = await fetch(`${base(service)}/health`, { signal: AbortSignal.timeout(30_000) });
      if (reply.ok) return;
    } catch {
      // Not up yet, or no network. Either way, try again until the limit.
    }
    await new Promise((r) => setTimeout(r, 2000));
  }
  throw new ApiError(0, "This service did not start. Check your connection, then try again.");
}

/** The service's own explanation when it gave one a person can read, or a plain one by status. */
export function explain(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (status === 401) return "Your sign-in was not accepted. Sign out, then sign in again.";
  if (status === 503 && typeof detail === "string" && detail.includes("database"))
    return "The database is switched off, so there is nothing to show. Start it, then try again.";
  if (typeof detail === "string") return /[.!?]$/.test(detail) ? detail : `${detail}.`;
  if (status === 422) return "Something in that request was not valid. Check it and try again.";
  return `The service could not do that (error ${status}). Try again.`;
}

async function call<T>(
  service: Service,
  method: string,
  path: string,
  body?: object | Blob,
): Promise<T> {
  await wake(service);
  const headers: Record<string, string> = {};
  const bearer = await token(service);
  if (bearer) headers.Authorization = `Bearer ${bearer}`;
  if (body) headers["Content-Type"] = body instanceof Blob ? body.type : "application/json";
  if (HAS_IMPORTED.has(service) && workspace() === "trial") headers["X-Workspace"] = "trial";
  let reply: Response;
  try {
    reply = await fetch(base(service) + path, {
      method,
      headers,
      body: body instanceof Blob ? body : body && JSON.stringify(body),
      signal: AbortSignal.timeout(120_000),
    });
  } catch {
    awake.delete(service);
    throw new ApiError(0, "No reply from the service. Check your connection, then try again.");
  }
  const json: unknown = await reply.json().catch(() => null);
  if (!reply.ok) throw new ApiError(reply.status, explain(reply.status, json));
  return json as T;
}

const id = encodeURIComponent;
const chosen = (c?: Columns) => (c ? `?columns=${id(JSON.stringify(c))}` : "");
const csv = (file: Blob) => new Blob([file], { type: "text/csv" }); // Windows calls it an Excel file

export const api = {
  invoices: () => call<Invoice[]>("invoices", "GET", "/invoices"),
  invoice: (i: string) => call<InvoiceDetail>("invoices", "GET", `/invoices/${id(i)}`),
  upload: (pdf: Blob) => call<InvoiceDetail>("invoices", "POST", "/invoices", pdf),
  approvals: () => call<Approval[]>("invoices", "GET", "/approvals"),
  approve: (i: string) => call("invoices", "POST", `/approvals/${id(i)}/approve`),
  reject: (i: string, reason: string) =>
    call("invoices", "POST", `/approvals/${id(i)}/reject`, { reason }),

  deliveries: () => call<Delivery[]>("late", "GET", "/deliveries"),
  plan: (c: number) => call<Plan>("late", "GET", `/plans/${c}`),
  draftPlan: (po_id: string, new_date: string) =>
    call<Plan>("late", "POST", "/plans", { po_id, new_date }),
  approvePlan: (c: number, messages: Record<string, string>) =>
    call("late", "POST", `/plans/${c}/approve`, { messages }),
  dismissPlan: (c: number, reason: string) =>
    call("late", "POST", `/plans/${c}/dismiss`, { reason }),

  imported: () => call<Imported>("late", "GET", "/trial"),
  checkImport: (kind: ImportKind, file: Blob, c?: Columns) =>
    call<ImportCheck>("late", "POST", `/trial/${kind}/check${chosen(c)}`, csv(file)),
  loadImport: (kind: ImportKind, file: Blob, c?: Columns) =>
    call<Imported>("late", "POST", `/trial/${kind}${chosen(c)}`, csv(file)),
  deleteImport: () => call<Imported>("late", "DELETE", "/trial"),

  notes: () => call<CustomerNote[]>("late", "GET", "/notes"),
  addNote: (customer: string, text: string) => call("late", "POST", "/notes", { customer, text }),
  approveNote: (n: number) => call("late", "POST", `/notes/${n}/approve`),
  forget: (customer: string) => call("late", "DELETE", `/notes?customer=${id(customer)}`),

  askOps: (question: string) => call<OpsAnswer>("ops", "POST", "/ask", { question }),
  askDocs: (question: string) =>
    call<DocsAnswer>("knowledge", "POST", "/knowledge/ask", { question }),
};
