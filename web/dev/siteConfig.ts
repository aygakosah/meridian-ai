// Writes staticwebapp.config.json at build time: the security headers of the deployed page.
import type { Plugin } from "vite";
import type { WebConfig } from "../src/config";

/** The page may run only its own code, and talk only to Microsoft sign-in and our four services. */
export function headers(config: WebConfig): Record<string, string> {
  const ours = Object.values(config.apis).map((a) => new URL(a.url).origin);
  return {
    "Content-Security-Policy": [
      "default-src 'none'",
      "script-src 'self'",
      "style-src 'self'",
      "font-src 'self'",
      "img-src 'self'",
      `connect-src 'self' https://login.microsoftonline.com ${ours.join(" ")}`,
      "base-uri 'none'",
      "form-action 'none'",
      "frame-ancestors 'none'",
    ].join("; "),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
  };
}

export function siteConfig(raw: string | undefined): Plugin {
  return {
    name: "site-config",
    apply: "build",
    generateBundle() {
      if (!raw) return this.warn("VITE_WEB_CONFIG is not set: this build can't sign anyone in");
      const source = JSON.stringify({ globalHeaders: headers(JSON.parse(raw) as WebConfig) }, null, 2);
      this.emitFile({ type: "asset", fileName: "staticwebapp.config.json", source });
    },
  };
}
