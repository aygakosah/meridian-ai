import { useEffect, useRef, useState, type DragEvent } from "react";
import { api } from "../api";
import { day, INVOICE_STATUS, plural, pounds, quantity, ROLES, words } from "../format";
import type { HistoryEvent, InvoiceDetail, InvoiceStatus } from "../types";
import { History, InvoiceTag, Loaded, Problem, useAction, useLoad, WithReason } from "../ui";

const MAX_BYTES = 4 * 1024 * 1024;
const ORDER = Object.keys(INVOICE_STATUS) as InvoiceStatus[];

export function Invoices({ open }: { open?: string }) {
  const list = useLoad(api.invoices, "invoices");
  const [only, setOnly] = useState<InvoiceStatus | "">("");
  return (
    <>
      <h1>Supplier invoices</h1>
      <div className={open ? "split has-open" : "split"}>
        <div className="list">
          <Upload onDone={list.reload} />
          <Loaded from={list} what="Loading invoices…">
            {(all) => {
              const shown = all.filter((i) => !only || i.status === only);
              const used = ORDER.filter((s) => all.some((i) => i.status === s));
              if (!all.length) return <p className="empty">No invoices yet. Add a PDF to start.</p>;
              return (
                <>
                  <label className="filter">
                    Show{" "}
                    <select value={only} onChange={(e) => setOnly(e.target.value as InvoiceStatus | "")}>
                      <option value="">All {all.length}</option>
                      {used.map((s) => (
                        <option key={s} value={s}>
                          {INVOICE_STATUS[s]} ({all.filter((i) => i.status === s).length})
                        </option>
                      ))}
                    </select>
                  </label>
                  <table className="rows">
                    <thead>
                      <tr>
                        <th>Invoice</th>
                        <th className="num">Before VAT</th>
                        <th>Due</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {shown.map((i) => (
                        <tr key={i.invoice_id} aria-current={i.invoice_id === open || undefined}>
                          <td>
                            <a href={`#/invoices/${i.invoice_id}`}>{i.invoice_number ?? "No number read"}</a>
                            <small>{i.supplier_name ?? "Supplier not read"}</small>
                          </td>
                          <td className="num">{pounds(i.net)}</td>
                          <td className="when">{day(i.due_date)}</td>
                          <td>
                            <InvoiceTag status={i.status} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </>
              );
            }}
          </Loaded>
        </div>
        {open ? (
          <Detail key={open} id={open} onChange={list.reload} />
        ) : (
          <p className="pick">Choose an invoice to see what was read, checked and decided.</p>
        )}
      </div>
    </>
  );
}

function Upload({ onDone }: { onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const { busy, error, run } = useAction();

  const send = (file: File | undefined) =>
    file &&
    run("upload", async () => {
      if (file.type !== "application/pdf") throw new Error("That file is not a PDF. Choose the invoice as a PDF.");
      if (file.size > MAX_BYTES) throw new Error("That PDF is larger than 4 MB. Choose a smaller one.");
      const invoice = await api.upload(file);
      onDone();
      location.hash = `#/invoices/${invoice.invoice_id}`;
    });
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    void send(e.dataTransfer.files[0]);
  };

  return (
    <div
      className={over ? "upload over" : "upload"}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
    >
      <input
        ref={input}
        type="file"
        accept="application/pdf"
        hidden
        onChange={(e) => {
          void send(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      <button type="button" className="primary" disabled={!!busy} onClick={() => input.current?.click()}>
        {busy ? "Reading and checking…" : "Add an invoice"}
      </button>
      <span role="status">{busy ? "This takes about ten seconds." : "or drop a PDF here, up to 5 pages"}</span>
      {error && <Problem text={error} />}
    </div>
  );
}

function happened(e: HistoryEvent): string {
  const to = e.to_status ? INVOICE_STATUS[e.to_status as InvoiceStatus].toLowerCase() : "";
  switch (e.action) {
    case "checked":
      return `Checked: ${to}${e.detail ? ` (${words(e.detail)})` : ""}.`;
    case "note":
      return "Note written for the clerk.";
    case "approved":
      return "Approved.";
    case "rejected":
      return `Rejected: ${e.detail}`;
    case "refused":
      return `Refused: ${e.detail}`;
    case "posting":
      return `${to === "posted" ? "Posted to the ledger." : `Posting: ${to}.`}${e.detail ? ` ${e.detail}` : ""}`;
    default:
      return `${words(e.action)}${e.detail ? `: ${e.detail}` : "."}`;
  }
}

function Detail({ id, onChange }: { id: string; onChange: () => void }) {
  const invoice = useLoad(() => api.invoice(id), id);
  const posting = invoice.data?.status === "ready_to_post";
  const reload = invoice.reload;
  useEffect(() => {
    if (!posting) return;
    let left = 18; // three minutes. After that the morning job tries again, so stop asking
    const timer = setInterval(() => {
      if (left-- > 0) void Promise.all([reload(), onChange()]);
      else clearInterval(timer);
    }, 10_000);
    return () => clearInterval(timer);
  }, [posting, reload, onChange]);
  return (
    <article className="detail">
      <a className="back" href="#/invoices">
        All invoices
      </a>
      <Loaded from={invoice} what="Loading the invoice…">
        {(i) => (
          <>
            <header>
              <h2>{i.invoice_number ?? "No number read"}</h2>
              <p>
                {i.supplier_name ?? "Supplier not read"} <InvoiceTag status={i.status} />
              </p>
            </header>
            <Decision
              invoice={i}
              onDone={() => {
                void invoice.reload();
                onChange();
              }}
            />
            {i.note && (
              <section className="note">
                <h3>What to sort out</h3>
                <p className="lead">{i.note.whats_wrong}</p>
                <dl>
                  <dt>Figures</dt>
                  <dd>{i.note.figures}</dd>
                  <dt>How sure</dt>
                  <dd>{i.note.how_sure}</dd>
                  <dt>What to do</dt>
                  <dd>{i.note.what_to_do}</dd>
                  <dt>Deadline</dt>
                  <dd>{i.note.deadline}</dd>
                </dl>
                <p className="small">Settle this with the buyer or the supplier. This page can’t clear it yet.</p>
              </section>
            )}
            <Read invoice={i} />
            <History events={i.events} explain={happened} />
          </>
        )}
      </Loaded>
    </article>
  );
}

function Decision({ invoice: i, onDone }: { invoice: InvoiceDetail; onDone: () => void }) {
  const { busy, error, run } = useAction();
  if (i.status === "on_hold")
    return (
      <p>
        Waiting for the goods to be booked in. Checked again every working morning until {day(i.recheck_until)}.
      </p>
    );
  if (i.status === "ready_to_post") return <p>Approved. It is posted within about a minute.</p>;
  if (i.status !== "awaiting_approval") return null;
  const raised = i.raised_by.length > 0 && ` Order raised by ${i.raised_by.join(", ")}.`;
  if (!i.can_decide)
    return (
      <p>
        Waiting for {ROLES[i.approver_role ?? ""] ?? "an approver"} until {day(i.approval_due)}. {i.why_not}
        {raised}
      </p>
    );
  return (
    <section className="decision">
      <p>
        {pounds(i.net)} before VAT needs {ROLES[i.approver_role ?? ""] ?? "an approver"} to decide by{" "}
        {day(i.approval_due)}. It passed every check.{raised}
      </p>
      <div className="buttons">
        <button
          type="button"
          className="primary"
          disabled={!!busy}
          onClick={() =>
            void run("approve", async () => {
              await api.approve(i.invoice_id);
              onDone();
            })
          }
        >
          {busy === "approve" ? "Approving…" : "Approve"}
        </button>
        <WithReason
          label="Reject"
          question="Why are you rejecting it?"
          busy={busy === "reject"}
          disabled={!!busy}
          onConfirm={(reason) =>
            void run("reject", async () => {
              await api.reject(i.invoice_id, reason);
              onDone();
            })
          }
        />
      </div>
      {error && <Problem text={error} />}
    </section>
  );
}

function Read({ invoice: { extracted: x } }: { invoice: InvoiceDetail }) {
  if (!x) return null;
  return (
    <section>
      <h3>Read from the PDF</h3>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Line</th>
              <th className="num">Qty</th>
              <th className="num">Each</th>
              <th className="num">Total</th>
            </tr>
          </thead>
          <tbody>
            {x.lines.map((l, n) => (
              <tr key={n}>
                <td>
                  {l.description ?? "No description read"}
                  <small className="code">{l.po_ref ?? "No order number"}</small>
                </td>
                <td className="num">{quantity(l.qty)}</td>
                <td className="num">{pounds(l.unit_price)}</td>
                <td className="num">{pounds(l.line_total)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th colSpan={3}>Before VAT</th>
              <td className="num">{pounds(x.net)}</td>
            </tr>
            <tr>
              <th colSpan={3}>VAT</th>
              <td className="num">{pounds(x.vat)}</td>
            </tr>
            <tr>
              <th colSpan={3}>To pay</th>
              <td className="num">{pounds(x.total)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="small">
        {plural(x.lines.length, "line")}. Invoice dated {day(x.invoice_date)}, payment due {day(x.due_date)}.
      </p>
    </section>
  );
}
