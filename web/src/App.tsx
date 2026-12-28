import { useEffect, useState } from "react";
import { wake } from "./api";
import { signIn, signOut } from "./auth";
import { config, SERVICES } from "./config";
import { Documents } from "./screens/Documents";
import { Import } from "./screens/Import";
import { Invoices } from "./screens/Invoices";
import { Late } from "./screens/Late";
import { Operations } from "./screens/Operations";
import { Overview } from "./screens/Overview";
import type { Workspace } from "./types";
import { Problem } from "./ui";
import { show, useWorkspace } from "./workspace";

const SCREENS = [
  ["", "Today"],
  ["late", "Late deliveries"],
  ["invoices", "Invoices"],
  ["operations", "Ask about orders"],
  ["documents", "Ask about policy"],
  ["import", "Import orders"],
] as const;

const DEMO_ONLY = new Set(["invoices", "documents"]);

function useRoute(): [string, string | undefined] {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const changed = () => setHash(location.hash);
    addEventListener("hashchange", changed);
    return () => removeEventListener("hashchange", changed);
  }, []);
  const [screen = "", item] = hash.replace(/^#\/?/, "").split("/");
  let decoded = item;
  try {
    decoded = item && decodeURIComponent(item);
  } catch {
    decoded = undefined; // a mistyped address
  }
  return [screen, decoded];
}

export function App({ name, problem }: { name: string | null; problem?: string }) {
  const [screen, item] = useRoute();
  const data = useWorkspace();
  useEffect(() => {
    // Start all four services now, so the first click does not have to wait for one.
    if (name) for (const s of SERVICES) wake(s).catch(() => {});
  }, [name]);
  useEffect(() => {
    const title = SCREENS.find(([path]) => path === screen)?.[1];
    document.title = title ? `${title} | Meridian operations` : "Meridian operations";
    scrollTo(0, 0);
  }, [screen]);

  if (!name) return <SignIn problem={problem} />;
  return (
    <>
      <header className="top">
        <a className="wordmark" href="#/">
          Meridian
        </a>
        <label className="data">
          Showing{" "}
          <select value={data} onChange={(e) => show(e.target.value as Workspace)}>
            <option value="demo">Meridian demo</option>
            <option value="trial">Imported orders</option>
          </select>
        </label>
        <span className="person">{name}</span>
        {config && (
          <button type="button" className="quiet" onClick={() => void signOut()}>
            Sign out
          </button>
        )}
      </header>
      <nav aria-label="Screens">
        {SCREENS.map(([path, label]) => (
          <a key={path} href={`#/${path}`} aria-current={path === screen ? "page" : undefined}>
            {label}
          </a>
        ))}
      </nav>
      <main>
        {data === "trial" && DEMO_ONLY.has(screen) && (
          <p className="caution">This screen still shows the Meridian demo. Imported orders work in Late deliveries and Ask about orders.</p>
        )}
        {screen === "" && <Overview key={data} data={data} />}
        {screen === "late" && <Late key={data} open={item} />}
        {screen === "import" && <Import />}
        {screen === "invoices" && <Invoices open={item} />}
        {/* These two stay in place while hidden, so an answer is not lost by looking elsewhere.
            Changing the data does clear the first: old answers would be about other orders. */}
        <div hidden={screen !== "operations"}>
          <Operations key={data} data={data} />
        </div>
        <div hidden={screen !== "documents"}>
          <Documents />
        </div>
        {!SCREENS.some(([path]) => path === screen) && (
          <p>
            There is no such screen. <a href="#/">Go to Today</a>
          </p>
        )}
      </main>
    </>
  );
}

function SignIn({ problem }: { problem?: string }) {
  const [leaving, setLeaving] = useState(false);
  const [error, setError] = useState(problem);
  return (
    <main className="signin">
      <h1>Meridian operations</h1>
      <p>Late deliveries, supplier invoices, and answers from the order system and company policy.</p>
      {error && <Problem text={error} />}
      <button
        type="button"
        className="primary"
        disabled={leaving}
        onClick={() => {
          setLeaving(true);
          signIn().catch(() => {
            setLeaving(false);
            setError("Could not reach Microsoft sign-in. Check your connection, then try again.");
          });
        }}
      >
        {leaving ? "Opening sign-in…" : "Sign in with Microsoft"}
      </button>
      <p className="small">Demonstration system. Every customer, supplier and order in it is made up.</p>
    </main>
  );
}
