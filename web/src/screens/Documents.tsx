import { api } from "../api";
import { day, withSources } from "../format";
import { Questions } from "./Questions";

export const Documents = () => (
  <Questions
    title="Ask about policy"
    intro="Answers come only from company documents you are allowed to read, and name the document and section. Each question stands alone."
    examples={[
      "How soon must a customer report damaged goods?",
      "Who can approve a credit note?",
      "What do I do if a delivery arrives without paperwork?",
    ]}
    waiting="Searching the documents…"
    ask={api.askDocs}
  >
    {(a, id) => (
      <>
        <p className="text">
          {withSources(a.answer).map((part, i) =>
            typeof part === "string" ? (
              part
            ) : (
              <sup key={i} title={a.citations.find((c) => c.id === part.source)?.title}>
                {part.source.slice(1)}
              </sup>
            ),
          )}
        </p>
        {a.citations.length > 0 && (
          <div className="sources">
            <h3>Sources</h3>
            <ul>
              {a.citations.map((c) => (
                <li key={`${id} ${c.id}`}>
                  <sup>{c.id.slice(1)}</sup> {c.title}, “{c.section}”
                  <small>
                    In force from {day(c.effective_date)}, file {c.source_file}
                  </small>
                </li>
              ))}
            </ul>
          </div>
        )}
      </>
    )}
  </Questions>
);
