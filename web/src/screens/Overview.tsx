import { api } from "../api";
import { day, plural, pounds, SITES } from "../format";
import type { Delivery, Workspace } from "../types";
import { Due, Loaded, useLoad } from "../ui";

/** Only what needs a person now. Everything else is on its own screen. */
export function Overview({ data }: { data: Workspace }) {
  const late = useLoad(api.deliveries, "late");
  return (
    <>
      <h1>What needs a person today</h1>
      <Deliveries late={late} />
      {data === "demo" && <InvoiceTasks />}
    </>
  );
}

function InvoiceTasks() {
  const approvals = useLoad(api.approvals, "approvals");
  const invoices = useLoad(api.invoices, "invoices");
  return (
    <>
      <section className="block">
        <h2>Invoices waiting for your approval</h2>
        <Loaded from={approvals} what="Loading approvals…">
          {(all) =>
            all.length ? (
              <ul className="todo">
                {all.map((a) => (
                  <li key={a.invoice_id}>
                    <a href={`#/invoices/${a.invoice_id}`}>{a.invoice_number}</a>
                    <span>{pounds(a.net)} before VAT</span>
                    <span className="when">decide by {day(a.approval_due)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="empty">Nothing is waiting for you.</p>
            )
          }
        </Loaded>
      </section>
      <section className="block">
        <h2>Invoices that need sorting out</h2>
        <Loaded from={invoices} what="Loading invoices…">
          {(all) => {
            const stuck = all
              .filter((i) => i.status === "exception")
              .sort((a, b) => (a.due_date ?? "9").localeCompare(b.due_date ?? "9"));
            if (!stuck.length) return <p className="empty">No invoice is stuck.</p>;
            return (
              <ul className="todo">
                {stuck.map((i) => (
                  <li key={i.invoice_id}>
                    <a href={`#/invoices/${i.invoice_id}`}>{i.invoice_number ?? "No number read"}</a>
                    <span>
                      {i.supplier_name ?? "Supplier not read"}, {pounds(i.net)}
                    </span>
                    <span className="when">payment due {day(i.due_date)}</span>
                  </li>
                ))}
              </ul>
            );
          }}
        </Loaded>
      </section>
    </>
  );
}

function Deliveries({ late }: { late: ReturnType<typeof useLoad<Delivery[]>> }) {
  return (
    <section className="block">
      <h2>Supplier deliveries customers are waiting for</h2>
      <Loaded from={late} what="Loading deliveries…">
        {(all) => {
          const open = all.filter((d) => d.plan_status !== "approved");
          const shown = open.slice(0, 6);
          if (!open.length) return <p className="empty">No customer is waiting for a delivery without a plan.</p>;
          return (
            <>
              <ul className="todo">
                {shown.map((d) => (
                  <li key={d.po_id}>
                    <a href={`#/late/${encodeURIComponent(d.po_id)}`}>{d.product}</a>
                    <span>
                      {d.supplier_name} to {SITES[d.site_id] ?? d.site_id}, {plural(d.orders, "order")} waiting
                      {d.key_accounts > 0 && `, ${plural(d.key_accounts, "key account")}`}
                    </span>
                    <Due date={d.expected_date} />
                  </li>
                ))}
              </ul>
              {open.length > shown.length && (
                <a className="more" href="#/late">
                  See all {open.length}
                </a>
              )}
            </>
          );
        }}
      </Loaded>
    </section>
  );
}
