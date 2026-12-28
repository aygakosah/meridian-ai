// Local development only: `npm run dev` runs the page against the real dev services.
// This passes /api/<service>/... on with a token from your own Azure CLI sign-in, so no sign-in
// page is needed. It is not part of the build.
import { execFile } from "node:child_process";
import type { IncomingMessage } from "node:http";
import { promisify } from "node:util";
import type { Plugin } from "vite";

const run = promisify(execFile);
const OUTPUTS = {
  knowledge: ["knowledge_url", "knowledge_api_client_id"],
  ops: ["ops_agent_url", "ops_agent_client_id"],
  invoices: ["ap_url", "ap_client_id"],
  late: ["late_url", "late_client_id"],
} as const;
const GUID = /^[0-9a-f-]{36}$/;

/** The server adds YOUR token, so only this page may use it, never another site open in the browser. */
export const fromThisPage = (headers: IncomingMessage["headers"]) =>
  headers["sec-fetch-site"] === "same-origin";

export function realServices(): Plugin {
  let outputs: Promise<Record<string, { value: string }>> | undefined;
  const tokens = new Map<string, { until: number; value: Promise<string> }>();

  const terraform = () =>
    (outputs ??= run("terraform", ["-chdir=../infra/envs/dev", "output", "-json"]).then((r) =>
      JSON.parse(r.stdout),
    ));

  function token(clientId: string): Promise<string> {
    if (!GUID.test(clientId)) throw new Error("unexpected client id"); // it goes through a shell
    const known = tokens.get(clientId);
    if (known && known.until > Date.now()) return known.value;
    const scope = `api://${clientId}/.default`;
    const args = ["account", "get-access-token", "--scope", scope, "--query", "accessToken", "-o", "tsv"];
    const value = run("az", args, { shell: true }).then((r) => r.stdout.trim()); // az is a .cmd on Windows
    value.catch(() => tokens.delete(clientId));
    tokens.set(clientId, { until: Date.now() + 5 * 60_000, value });
    return value;
  }

  return {
    name: "real-services",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use("/api", async (req, res) => {
        const [, service = "", ...rest] = (req.url ?? "").split("/");
        const names = OUTPUTS[service as keyof typeof OUTPUTS];
        res.setHeader("Content-Type", "application/json");
        if (!names || !fromThisPage(req.headers)) {
          res.statusCode = 403;
          return res.end('{"detail":"Only the local page may use this"}');
        }
        try {
          const all = await terraform();
          const chunks: Buffer[] = [];
          for await (const chunk of req) chunks.push(chunk as Buffer);
          // LATE_URL=http://127.0.0.1:8003 npm run dev: use your own copy of one service.
          const own = process.env[`${service.toUpperCase()}_URL`];
          const reply = await fetch(`${own ?? all[names[0]]!.value}/${rest.join("/")}`, {
            method: req.method,
            headers: {
              Authorization: `Bearer ${await token(all[names[1]]!.value)}`,
              "Content-Type": req.headers["content-type"] ?? "application/json",
              ...(req.headers["x-workspace"] === "trial" && { "X-Workspace": "trial" }),
            },
            body: chunks.length ? Buffer.concat(chunks) : undefined,
          });
          res.statusCode = reply.status;
          res.end(await reply.text());
        } catch (err) {
          server.config.logger.error(`/api/${service}: ${(err as Error).name}`); // never the token
          res.statusCode = 502;
          res.end('{"detail":"The local server could not reach that service. Run az login?"}');
        }
      });
    },
  };
}
