// What the services send back. Money in invoices arrives as text, so no pennies are lost.

export type InvoiceStatus =
  | "on_hold"
  | "exception"
  | "awaiting_approval"
  | "ready_to_post"
  | "posted"
  | "rejected";

export interface Invoice {
  invoice_id: string;
  invoice_number: string | null;
  supplier_name: string | null;
  net: string | null;
  status: InvoiceStatus;
  first_seen: string;
  due_date: string | null;
}

export interface InvoiceLine {
  description: string | null;
  qty: string | null;
  unit_price: string | null;
  line_total: string | null;
  po_ref: string | null;
}

// The reader also sends a confidence for each field. The page leaves it out on purpose: in Week 7
// wrong dates scored 0.98, so a high score would only make a mistake look safe.
export interface InvoiceDetail extends Invoice {
  approver_role: string | null;
  approval_due: string | null;
  recheck_until: string | null;
  raised_by: string[];
  extracted: {
    supplier_name: string | null;
    invoice_number: string | null;
    invoice_date: string | null;
    due_date: string | null;
    net: string | null;
    vat: string | null;
    total: string | null;
    lines: InvoiceLine[];
    } | null;
  note: {
    whats_wrong: string;
    figures: string;
    how_sure: string;
    what_to_do: string;
    deadline: string;
  } | null;
  events: HistoryEvent[];
  can_decide: boolean;
  why_not: string | null;
}

export interface Approval {
  invoice_id: string;
  invoice_number: string;
  net: string;
  due_date: string | null;
  approval_due: string;
}

export interface HistoryEvent {
  at: string;
  who: string;
  action: string;
  detail: string;
  to_status?: string | null;
}

export type PlanStatus = "draft" | "approved" | "dismissed";

export interface Delivery {
  po_id: string;
  supplier_name: string;
  product: string;
  site_id: string;
  expected_date: string;
  orders: number;
  key_accounts: number;
  first_promised: string;
  case_id: number | null;
  plan_status: PlanStatus | null;
}

export interface PlannedOrder {
  order_id: string;
  customer: string;
  key_account: boolean;
  qty: number;
  value_gbp: number;
  promised: string;
  option: "transfer" | "express" | "wait";
  new_date: string;
  message: string | null;
  written_by: string | null;
}

export interface Plan {
  case_id: number;
  po_id: string;
  status: PlanStatus;
  supplier: string;
  product: string;
  site: string;
  spare_site: string;
  spare_stock: number;
  moved_qty: number;
  delivery_date: string;
  created_at: string;
  brief: string;
  brief_by: string;
  orders: PlannedOrder[];
  events: HistoryEvent[];
}

/** Our own demo data, or the orders a company has imported. */
export type Workspace = "demo" | "trial";

export type ImportKind = "orders" | "stock";
export type Columns = Record<string, string | null>;

export interface ImportCheck {
  columns: { key: string; label: string; required: boolean; chosen: string | null }[];
  headers: { name: string; example: string }[];
  missing: string[];
  ready: number;
  left_out: number;
  waiting: number;
  problems: { row: number; column: string; value: string; what: string }[];
  problems_total: number;
}

export interface Imported {
  orders: number;
  waiting: number;
  stock: number;
  loaded_at: string | null;
}

export interface CustomerNote {
  note_id: number;
  customer: string;
  text: string;
  expires: string;
  approved: boolean;
}

export interface OpsAnswer {
  answer: string;
  looked_up: { tool: string; arguments: unknown }[];
  outcome: string;
}

export interface Citation {
  id: string;
  title: string;
  section: string;
  effective_date: string;
  source_file: string;
}

export interface DocsAnswer {
  answer: string;
  citations: Citation[];
  guard: string;
}
