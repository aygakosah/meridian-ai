import { api } from "../api";
import { lookUp, plainDates } from "../format";
import { Questions } from "./Questions";

export const Operations = () => (
  <Questions
    title="Ask about orders"
    intro="Answers come from the order system. Each answer lists what was looked up, so you can check the site and the dates. Each question stands alone."
    examples={[
      "Which Leeds orders might be late this week, and why?",
      "What was our on-time rate last month by site?",
      "Which suppliers held up the most orders in the last 4 weeks?",
    ]}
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
          <p className="small">Nothing was looked up in the order system for this answer.</p>
        )}
      </>
    )}
  </Questions>
);
