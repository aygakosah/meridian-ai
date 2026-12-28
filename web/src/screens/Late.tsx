import { useState } from "react";
import { api } from "../api";
import { dateInput, day, plural, pounds, SITES, words } from "../format";
import type { Delivery, HistoryEvent, Plan, PlannedOrder } from "../types";
import { Due, History, Loaded, Problem, useAction, useLoad, WithReason } from "../ui";

const MAX_DAYS_LATE = 90; // the service refuses anything later

export function Late({ open }: { open?: string }) {
  const list = useLoad(api.deliveries, "deliveries");
  return (
    <>
      <h1>Late deliveries</h1>
      <div className={open ? "split has-open" : "split"}>
        <div className="list">
          <p className="intro">
            Supplier deliveries that have not arrived and that customers are waiting for. When a supplier gives a new
            date, choose the delivery to plan what happens to each order.
          </p>
          <Loaded from={list} what="Loading deliveries…">
            {(all) =>
              all.length ? (
                <table className="rows">
                  <thead>
                    <tr>
                      <th>Delivery</th>
                      <th>To</th>
                      <th className="num">Orders</th>
                      <th>Plan</th>
                    </tr>
                  </thead>
                  <tbody>
                    {all.map((d) => (
                      <tr key={d.po_id} aria-current={d.po_id === open || undefined}>
                        <td>
                          <a href={`#/late/${encodeURIComponent(d.po_id)}`}>{d.product}</a>
                          <small>
                            {d.supplier_name}, <Due date={d.expected_date} />
                          </small>
                        </td>
                        <td>{SITES[d.site_id] ?? d.site_id}</td>
                        <td className="num">
                          {d.orders}
                          {d.key_accounts > 0 && <small>{d.key_accounts} key</small>}
                        </td>
                        <td>
                          <span className={`tag tag-${d.plan_status ?? "none"}`}>
                            {d.plan_status ? words(d.plan_status) : "none yet"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="empty">No customer is waiting for a late delivery.</p>
              )
            }
          </Loaded>
          <Notes />
        </div>
        {!open ? (
          <p className="pick">Choose a delivery to make or read its plan.</p>
        ) : (
          <article className="detail" key={open}>
            <a className="back" href="#/late">
              All deliveries
            </a>
            {list.data && <Chosen delivery={list.data.find((d) => d.po_id === open)} onChange={list.reload} />}
          </article>
        )}
      </div>
    </>
  );
}

function Chosen({ delivery: d, onChange }: { delivery?: Delivery; onChange: () => Promise<void> }) {
  if (!d) return <p>No customer is waiting for this delivery now.</p>;
  return (
    <>
      <header>
        <h2>{d.product}</h2>
        <p>
          {d.po_id} from {d.supplier_name} to {SITES[d.site_id] ?? d.site_id}, <Due date={d.expected_date} />
        </p>
      </header>
      {d.case_id === null ? (
        <NewDate delivery={d} onDone={onChange} />
      ) : (
        <PlanView key={d.case_id} delivery={d} caseId={d.case_id} onChange={onChange} />
      )}
    </>
  );
}

function NewDate({
  delivery: d,
  onDone,
  again = false,
}: {
  delivery: Delivery;
  onDone: () => Promise<void>;
  again?: boolean;
}) {
  const [date, setDate] = useState("");
  const { busy, error, run } = useAction();
  return (
    <form
      className="newdate"
      onSubmit={(e) => {
        e.preventDefault();
        void run("draft", async () => {
          await api.draftPlan(d.po_id, date);
          await onDone();
        });
      }}
    >
      <label>
        New date from the supplier
        <input
          type="date"
          required
          value={date}
          min={dateInput(1)}
          max={dateInput(MAX_DAYS_LATE)}
          onChange={(e) => setDate(e.target.value)}
        />
      </label>
      <button type="submit" className={again ? undefined : "primary"} disabled={!!busy || !date}>
        {busy ? "Working out the plan…" : again ? "Make a new draft" : "Make a plan"}
      </button>
      {!again && (
        <p className="small">
          Shares out spare stock, key accounts first, then drafts a message for each customer whose order will be late.
          Nothing changes until you approve it.
        </p>
      )}
      {error && <Problem text={error} />}
    </form>
  );
}

function PlanView(props: { delivery: Delivery; caseId: number; onChange: () => Promise<void> }) {
  const plan = useLoad(() => api.plan(props.caseId), String(props.caseId));
  const refresh = async () => {
    await Promise.all([plan.reload(), props.onChange()]);
  };
  return (
    <Loaded from={plan} what="Loading the plan…">
      {(p) => <PlanBody key={`${p.case_id} ${p.status}`} plan={p} delivery={props.delivery} refresh={refresh} />}
    </Loaded>
  );
}

const what = (o: PlannedOrder, p: Plan) =>
  ({
    transfer: `Send from ${p.spare_site}`,
    express: "Send by express", // does not wait for the late delivery
    wait: "Wait for the delivery",
  })[o.option];

function happened(e: HistoryEvent): string {
  switch (e.action) {
    case "drafted":
      return "Plan drafted.";
    case "approved":
      return `Approved${e.detail && !e.detail.startsWith("0 ") ? `, ${e.detail.replace(/^1 message\(s\)/, "1 message").replace("message(s)", "messages")}` : ""}.`;
    case "refused":
      return `Refused: ${e.detail}`;
    case "dismissed":
      return `Dismissed: ${e.detail}`;
    default:
      return `${words(e.action)}${e.detail ? `: ${e.detail}` : "."}`;
  }
}

function PlanBody({ plan: p, delivery, refresh }: { plan: Plan; delivery: Delivery; refresh: () => Promise<void> }) {
  const [edits, setEdits] = useState<Record<string, string>>({});
  const { busy, error, run } = useAction();
  const draft = p.status === "draft";
  const toTell = p.orders.filter((o) => o.message !== null);
  const onTime = p.orders.length - p.orders.filter((o) => o.new_date > o.promised).length;
  return (
    <>
      <section>
        <p className="lead">
          New date {day(p.delivery_date)}. {onTime} of {plural(p.orders.length, "order")} still{" "}
          {onTime === 1 ? "arrives" : "arrive"} on time.
        </p>
        <p>
          {p.moved_qty > 0
            ? `Move ${p.moved_qty} of ${p.spare_stock} spare units from ${p.spare_site} to these orders.`
            : `No spare stock is used (${p.spare_stock} spare at ${p.spare_site}).`}
        </p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Customer</th>
                <th className="num">Units</th>
                <th>New date</th>
                <th>What to do</th>
              </tr>
            </thead>
            <tbody>
              {p.orders.map((o) => (
                <tr key={o.order_id}>
                  <td>
                    {o.customer}
                    <small>
                      <span className="code">{o.order_id}</span>
                      {o.key_account && ", key account"}
                    </small>
                  </td>
                  <td className="num">
                    {o.qty}
                    <small>{pounds(o.value_gbp).replace(".00", "")}</small>
                  </td>
                  <td>
                    <span className={o.new_date > o.promised ? "when overdue" : "when"}>{day(o.new_date)}</span>
                    <small>{o.new_date > o.promised ? `promised ${day(o.promised)}` : "on time"}</small>
                  </td>
                  <td>{what(o, p)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {toTell.length > 0 && (
        <section>
          <h3>{draft ? "Messages to check" : "Messages"}</h3>
          {toTell.map((o) =>
            draft ? (
              <label className="message" key={o.order_id}>
                {o.customer}
                <textarea
                  rows={3}
                  maxLength={1000}
                  value={edits[o.order_id] ?? o.message ?? ""}
                  onChange={(e) => setEdits({ ...edits, [o.order_id]: e.target.value })}
                />
              </label>
            ) : (
              <div className="message" key={o.order_id}>
                <strong>{o.customer}</strong>
                <p>{o.message}</p>
              </div>
            ),
          )}
        </section>
      )}
      {draft && (
        <section className="decision">
          <p>
            Approving records your decision and these messages. Nothing is sent to a customer and no stock is moved: do
            both the usual way.
          </p>
          <div className="buttons">
            <button
              type="button"
              className="primary"
              disabled={!!busy || Object.values(edits).some((t) => !t.trim())}
              onClick={() =>
                void run("approve", async () => {
                  const changed = toTell.filter((o) => (edits[o.order_id] ?? o.message) !== o.message);
                  await api.approvePlan(p.case_id, Object.fromEntries(changed.map((o) => [o.order_id, edits[o.order_id]!])));
                  await refresh();
                })
              }
            >
              {busy === "approve" ? "Approving…" : "Approve this plan"}
            </button>
            <WithReason
              label="Dismiss"
              question="Why are you dismissing it?"
              busy={busy === "dismiss"}
              disabled={!!busy}
              onConfirm={(reason) =>
                void run("dismiss", async () => {
                  await api.dismissPlan(p.case_id, reason);
                  await refresh();
                })
              }
            />
          </div>
          {error && <Problem text={error} />}
          <details>
            <summary>The supplier changed the date again</summary>
            <NewDate delivery={delivery} onDone={refresh} again />
          </details>
        </section>
      )}
      <History events={p.events} explain={happened} />
    </>
  );
}

function Notes() {
  const notes = useLoad(api.notes, "notes");
  const { busy, error, run } = useAction();
  const [customer, setCustomer] = useState("");
  const [text, setText] = useState("");
  const act = (name: string, action: () => Promise<unknown>) =>
    void run(name, async () => {
      await action();
      await notes.reload();
    });
  return (
    <details className="notes">
      <summary>Customer notes</summary>
      <p className="small">
        A note, such as “no deliveries before 10”, is used when messages are drafted. It counts only after someone
        approves it, and expires after 180 days.
      </p>
      <Loaded from={notes} what="Loading notes…">
        {(all) => (
          <ul>
            {all.map((n) => (
              <li key={n.note_id}>
                <strong>{n.customer}</strong>
                <span>{n.text}</span>
                <small>
                  {n.approved ? "In use" : "Not approved yet"}, until {day(n.expires)}
                </small>
                <div className="buttons">
                  {!n.approved && (
                    <button type="button" disabled={!!busy} onClick={() => act("ok", () => api.approveNote(n.note_id))}>
                      Approve note
                    </button>
                  )}
                  <button
                    type="button"
                    className="quiet"
                    disabled={!!busy}
                    onClick={() => {
                      if (confirm(`Delete every note about ${n.customer}?`)) act("forget", () => api.forget(n.customer));
                    }}
                  >
                    Delete this customer’s notes
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          act("add", async () => {
            await api.addNote(customer.trim(), text.trim());
            setText("");
          });
        }}
      >
        <label>
          Customer, as written in the order system
          <input value={customer} maxLength={200} required onChange={(e) => setCustomer(e.target.value)} />
        </label>
        <label>
          Note
          <input value={text} maxLength={200} required onChange={(e) => setText(e.target.value)} />
        </label>
        <button type="submit" disabled={!!busy || !customer.trim() || !text.trim()}>
          {busy === "add" ? "Adding…" : "Add note"}
        </button>
        {error && <Problem text={error} />}
      </form>
    </details>
  );
}
