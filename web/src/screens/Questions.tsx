import { useState, type ReactNode } from "react";
import { problemText, Problem, Waiting } from "../ui";

interface Entry<T> {
  id: number;
  question: string;
  answer?: T;
  error?: string;
}

/** Ask, wait, read. Newest first. Each question stands alone: the services keep no conversation. */
export function Questions<T>(props: {
  title: string;
  intro: string;
  examples: string[];
  waiting: string;
  ask: (question: string) => Promise<T>;
  children: (answer: T, id: number) => ReactNode;
}) {
  const [entries, setEntries] = useState<Entry<T>[]>([]);
  const [draft, setDraft] = useState("");
  const busy = entries.some((e) => !e.answer && !e.error);

  async function send(question: string, id = Date.now()) {
    const text = question.trim();
    if (!text || busy) return;
    const put = (e: Entry<T>) => setEntries((all) => [e, ...all.filter((x) => x.id !== id)]);
    put({ id, question: text });
    setDraft("");
    try {
      put({ id, question: text, answer: await props.ask(text) });
    } catch (err) {
      put({ id, question: text, error: problemText(err) });
    }
  }

  return (
    <div className="questions">
      <h1>{props.title}</h1>
      <p className="intro">{props.intro}</p>
      <form
        className="ask"
        onSubmit={(e) => {
          e.preventDefault();
          void send(draft);
        }}
      >
        <label htmlFor={props.title}>Your question</label>
        <textarea
          id={props.title}
          rows={2}
          maxLength={2000}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void send(draft);
            }
          }}
        />
        <button type="submit" className="primary" disabled={busy || !draft.trim()}>
          Ask
        </button>
      </form>
      {!entries.length && (
        <ul className="examples">
          {props.examples.map((q) => (
            <li key={q}>
              <button type="button" onClick={() => void send(q)}>
                {q}
              </button>
            </li>
          ))}
        </ul>
      )}
      {entries.map((e) => (
        <article key={e.id} className="answer">
          <h2>{e.question}</h2>
          <div aria-live="polite">
            {e.answer !== undefined && props.children(e.answer, e.id)}
            {e.error && <Problem text={e.error} retry={() => void send(e.question, e.id)} />}
            {!e.answer && !e.error && <Waiting what={props.waiting} />}
          </div>
        </article>
      ))}
    </div>
  );
}
