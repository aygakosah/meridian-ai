import { useRef, useState } from "react";
import { api } from "../api";
import { download, exampleOrders, exampleStock } from "../example";
import { moment, plural } from "../format";
import type { Columns, ImportCheck, ImportKind } from "../types";
import { Loaded, Problem, useAction, useLoad } from "../ui";
import { show } from "../workspace";

const KIND = {
  orders: { title: "1. Orders", one: "order", file: "orders" },
  stock: { title: "2. Spare stock (optional)", one: "stock line", file: "spare stock" },
};

export function Import() {
  const now = useLoad(api.imported, "imported");
  return (
    <>
      <h1>Use your own orders</h1>
      <p className="intro">
        Load a spreadsheet of orders, then use Late deliveries and Ask about orders on your own business. It is kept in a separate database, away
        from the demo.
      </p>
      <p className="caution">
        <strong>Made-up or anonymised files only.</strong> Swap customer names for codes, and leave out people’s names,
        addresses and phone numbers. Real customer data needs a written agreement first.
      </p>
      <Loaded from={now} what="Checking what is loaded…">
        {(n) => (
          <>
            {n.loaded_at && <Current now={n} onDelete={now.reload} />}
            <Step kind="orders" replaces={n.orders > 0} onDone={now.reload} />
            {n.orders > 0 && <Step kind="stock" replaces={n.stock > 0} onDone={now.reload} />}
          </>
        )}
      </Loaded>
    </>
  );
}

function Current(props: {
  now: { orders: number; waiting: number; stock: number; loaded_at: string | null };
  onDelete: () => Promise<void>;
}) {
  const { orders, waiting, stock, loaded_at } = props.now;
  const { busy, error, run } = useAction();
  return (
    <section className="block panel">
      <h2>Loaded {moment(loaded_at!)}</h2>
      <p>
        {plural(orders, "order")}, {plural(waiting, "supplier delivery", "supplier deliveries")} that customers are
        waiting for, and spare stock for {plural(stock, "product and site", "products and sites")}.
      </p>
      <div className="buttons">
        <button
          type="button"
          className="primary"
          onClick={() => {
            show("trial");
            location.hash = "#/late";
          }}
        >
          See late deliveries
        </button>
        <button
          type="button"
          disabled={!!busy}
          onClick={() => {
            if (confirm("Delete all imported orders, and the plans and notes made from them?"))
              void run("delete", async () => {
                await api.deleteImport();
                show("demo");
                await props.onDelete();
              });
          }}
        >
          {busy ? "Deleting…" : "Delete imported data"}
        </button>
      </div>
      {error && <Problem text={error} />}
    </section>
  );
}

function Step({ kind, replaces, onDone }: { kind: ImportKind; replaces: boolean; onDone: () => Promise<void> }) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File>();
  const [check, setCheck] = useState<ImportCheck>();
  const { busy, error, run } = useAction();
  const words = KIND[kind];
  const chosen = (c: ImportCheck): Columns => Object.fromEntries(c.columns.map((x) => [x.key, x.chosen]));

  const look = (f: File, columns?: Columns) =>
    void run("check", async () => {
      setFile(f);
      if (!columns) setCheck(undefined);
      setCheck(await api.checkImport(kind, f, columns));
    });

  return (
    <section className="block panel">
      <h2>{words.title}</h2>
      <p className="small">
        {kind === "orders"
          ? "A CSV file with one row for each product on an order. Your own column names are fine. Up to 20,000 rows."
          : "What each site has on the shelf that is not promised to anyone. Plans use it to save orders."}
      </p>
      <div className="buttons">
        <input
          ref={input}
          type="file"
          accept=".csv,.txt,text/csv"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) look(f);
          }}
        />
        <button type="button" className={check ? undefined : "primary"} disabled={!!busy} onClick={() => input.current?.click()}>
          {check ? "Choose another file" : `Choose ${words.file} file`}
        </button>
        <button
          type="button"
          className="quiet"
          onClick={() =>
            kind === "orders"
              ? download("example-orders.csv", exampleOrders())
              : download("example-stock.csv", exampleStock())
          }
        >
          Download a made-up example
        </button>
        {busy === "check" && <span role="status">Checking…</span>}
      </div>
      {error && <Problem text={error} />}
      {check && file && (
        <>
          <h3>Columns in {file.name}</h3>
          <Choices
            check={check}
            disabled={!!busy}
            onChange={(key, column) => look(file, { ...chosen(check), [key]: column })}
          />
          {check.missing.length > 0 ? (
            <Problem text={`Choose a column for: ${check.missing.join(", ")}.`} />
          ) : (
            <>
              <Problems check={check} one={words.one} />
              <div className="buttons">
                <button
                  type="button"
                  className="primary"
                  disabled={!!busy || !check.ready}
                  onClick={() =>
                    void run("load", async () => {
                      await api.loadImport(kind, file, chosen(check));
                      setCheck(undefined);
                      await onDone();
                    })
                  }
                >
                  {busy === "load" ? "Loading…" : `Load ${plural(check.ready, words.one)}`}
                </button>
              </div>
              {replaces && check.ready > 0 && (
                <p className="small">
                  {kind === "orders"
                    ? "This replaces everything imported before, with its stock, plans and notes."
                    : "This replaces the spare stock imported before."}
                </p>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}

function Choices(props: {
  check: ImportCheck;
  disabled: boolean;
  onChange: (key: string, column: string | null) => void;
}) {
  const { columns, headers } = props.check;
  return (
    <div className="scroll">
      <table className="choices">
        <thead>
          <tr>
            <th>We need</th>
            <th>Your column</th>
            <th>First value</th>
          </tr>
        </thead>
        <tbody>
          {columns.map((c) => (
            <tr key={c.key}>
              <td>
                <label htmlFor={`column-${c.key}`}>{c.label}</label>
                {!c.required && <small>optional</small>}
              </td>
              <td>
                <select
                  id={`column-${c.key}`}
                  value={c.chosen ?? ""}
                  disabled={props.disabled}
                  onChange={(e) => props.onChange(c.key, e.target.value || null)}
                >
                  <option value="">Not in my file</option>
                  {headers.map((h) => (
                    <option key={h.name}>{h.name}</option>
                  ))}
                </select>
              </td>
              <td className="small">{headers.find((h) => h.name === c.chosen)?.example}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Problems({ check: c, one }: { check: ImportCheck; one: string }) {
  const waiting = one === "order" && (
    <>
      {" "}
      {c.waiting
        ? `Customers are waiting for ${plural(c.waiting, "supplier delivery", "supplier deliveries")}.`
        : "None of them waits for a supplier delivery, so Late deliveries will be empty. Check the supplier columns."}
    </>
  );
  return (
    <>
      <p className="lead">
        {plural(c.ready, one)} ready to load.{waiting}
      </p>
      {c.left_out > 0 && (
        <>
          <p>
            {plural(c.left_out, one)} will be left out.{" "}
            {one === "order" && "An order with one wrong row is left out whole, so it never looks complete when it is not."}
          </p>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th className="num">Row</th>
                  <th>Column</th>
                  <th>In your file</th>
                  <th>What is wrong</th>
                </tr>
              </thead>
              <tbody>
                {c.problems.map((p, i) => (
                  <tr key={i}>
                    <td className="num">{p.row}</td>
                    <td>{p.column}</td>
                    <td>{p.value || "Empty"}</td>
                    <td>{p.what}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {c.problems_total > c.problems.length && (
            <p className="small">
              Showing the first {c.problems.length} of {c.problems_total} problems.
            </p>
          )}
        </>
      )}
    </>
  );
}
