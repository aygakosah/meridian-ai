import { api } from "../api";
import { lookUp, plainDates } from "../format";
import type { Workspace } from "../types";
import { Questions } from "./Questions";

const EXAMPLES: Record<Workspace, string[]> = {
  demo: [
    "Which Leeds orders might be late this week, and why?",
    "What was our on-time rate last month by site?",
    "Which suppliers held up the most orders in the last 4 weeks?",
  ],
  trial: [
    "Which orders might be late in the next two weeks, and why?",
    "Which three customers have the most open orders by value?",
    "Which orders are already past their promised date?",
  ],
};

export const Operations = ({ data }: { data: Workspace }) => (
  <Questions
    title="Ask about orders"
    intro={`Answers come from ${data === "trial" ? "the orders you imported" : "the order system"}. Each answer lists what was looked up, so you can check the site and the dates. Each question stands alone.`}
    examples={EXAMPLES[data]}
    waiting="Looking it up. Most answers take 10 to 30 seconds."
    ask={api.askOps}
  >
    {(a) => (
      <>
        <p className="text">{plainDates(a.answer)}</p>
        {a.looked_up.length ? (
          <div className="sources">
            <h3>Looked up</h3>
            <ul>
              {a.looked_up.map((l, i) => {
                const { title, facts, sql } = lookUp(l.tool, l.arguments);
                return (
                  <li key={i}>
                    {title}
                    {facts.length > 0 && `: ${facts.join(", ")}`}
                    {sql && (
                      <details>
                        <summary>Show the query</summary>
                        <pre>{sql}</pre>
                      </details>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ) : (
          <p className="small">Nothing was looked up for this answer.</p>
        )}
      </>
    )}
  </Questions>
);
