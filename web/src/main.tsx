import "@fontsource-variable/schibsted-grotesk/wght.css";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { start } from "./auth";
import "./styles.css";

const root = createRoot(document.getElementById("root")!);

start().then(
  (name) => root.render(<App name={name} />),
  () => root.render(<App name={null} problem="Sign-in did not finish. Try again." />),
);
