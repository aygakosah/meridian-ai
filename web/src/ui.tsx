import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { dateInput, day, INVOICE_STATUS, moment, words } from "./format";
import type { HistoryEvent, InvoiceStatus } from "./types";

export const problemText = (err: unknown) =>
  err instanceof Error ? err.message : "Something went wrong. Try again.";

/** Load something for the screen. A reply that arrives after the person moved on is dropped. */
export function useLoad<T>(load: () => Promise<T>, key: string) {
  const [state, setState] = useState<{ data?: T; error?: string; loading: boolean }>({ loading: true });
  const latest = useRef(0);
  const fn = useRef(load);
  fn.current = load;
  const reload = useCallback(async () => {
    const mine = ++latest.current;
    setState((s) => ({ ...s, error: undefined, loading: true }));
    try {
      const data = await fn.current();
      if (mine === latest.current) setState({ data, loading: false });
    } catch (err) {
      if (mine === latest.current) setState((s) => ({ ...s, error: problemText(err), loading: false }));
    }
  }, []);
  useEffect(() => {
    setState({ loading: true });
    void reload();
    return () => void latest.current++;
  }, [key, reload]);
  return { ...state, reload };
}

/** Run one action at a time, and keep its error next to the button that caused it. */
export function useAction() {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const running = useRef(false);
  async function run(name: string, action: () => Promise<unknown>) {
    if (running.current) return;
    running.current = true;
    setBusy(name);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(problemText(err));
    } finally {
      running.current = false;
      setBusy(null);
    }
  }
  return { busy, error, run };
}

export function Waiting({ what }: { what: string }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setSlow(true), 4000);
    return () => clearTimeout(t);
  }, []);
  return (
    <p className="waiting" role="status">
      {what}
      {slow && " The services switch off when nobody uses them. Starting one takes up to a minute."}
    </p>
  );
}

export function Problem({ text, retry }: { text: string; retry?: () => void }) {
  return (
    <div className="problem" role="alert">
      <p>{text}</p>
      {retry && (
        <button type="button" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function Loaded<T>(props: {
  from: { data?: T; error?: string; loading: boolean; reload: () => void };
  what: string;
  children: (data: T) => ReactNode;
}) {
  const { data, error, reload } = props.from;
  return (
    <>
      {error && <Problem text={error} retry={reload} />}
      {data !== undefined ? props.children(data) : !error && <Waiting what={props.what} />}
    </>
  );
}

export const InvoiceTag = ({ status }: { status: InvoiceStatus }) => (
  <span className={`tag tag-${status}`}>{INVOICE_STATUS[status]}</span>
);

/** When a supplier delivery should arrive, or should have. */
export const Due = ({ date }: { date: string }) =>
  date < dateInput() ? (
    <span className="when overdue">was due {day(date)}</span>
  ) : (
    <span className="when">due {day(date)}</span>
  );

/** A reason is always recorded, so ask for it before doing anything. */
export function WithReason(props: {
  label: string;
  question: string;
  busy: boolean;
  disabled: boolean;
  onConfirm: (reason: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  if (!open)
    return (
      <button type="button" disabled={props.disabled} onClick={() => setOpen(true)}>
        {props.label}
      </button>
    );
  return (
    <form
      className="reason"
      onSubmit={(e) => {
        e.preventDefault();
        if (reason.trim()) props.onConfirm(reason.trim());
      }}
    >
      <label>
        {props.question}
        <input value={reason} maxLength={500} required autoFocus onChange={(e) => setReason(e.target.value)} />
      </label>
      <div className="buttons">
        <button type="submit" disabled={props.disabled || !reason.trim()}>
          {props.busy ? "Saving…" : props.label}
        </button>
        <button type="button" className="quiet" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export function History({ events, explain }: { events: HistoryEvent[]; explain: (e: HistoryEvent) => string }) {
  return (
    <section>
      <h3>History</h3>
      <ol className="history">
        {events.map((e, i) => (
          <li key={i}>
            <time dateTime={e.at}>{moment(e.at)}</time>
            <span>
              {explain(e) || words(e.action)} <span className="by">{e.who === "system" ? "automatic" : `by ${e.who}`}</span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
