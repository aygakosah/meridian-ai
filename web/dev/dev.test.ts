import { expect, test } from "vitest";
import { fromThisPage } from "./realServices";
import { headers } from "./siteConfig";

test("another website open in the same browser can't use the local server's sign-in", () => {
  expect(fromThisPage({ "sec-fetch-site": "same-origin" })).toBe(true);
  for (const site of ["cross-site", "same-site", "none", undefined])
    expect(fromThisPage({ "sec-fetch-site": site })).toBe(false);
});

test("the deployed page may talk only to sign-in and our own services", () => {
  const api = (n: string) => ({ url: `https://${n}.example`, scope: "s" });
  const csp = headers({
    tenantId: "t",
    clientId: "c",
    apis: { knowledge: api("k"), ops: api("o"), invoices: api("i"), late: api("l") },
  })["Content-Security-Policy"]!;
  expect(csp).toContain(
    "connect-src 'self' https://login.microsoftonline.com https://k.example https://o.example https://i.example https://l.example",
  );
  expect(csp).not.toMatch(/unsafe|\*/);
});
