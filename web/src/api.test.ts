import { afterEach, expect, test, vi } from "vitest";
import { ApiError, api, explain } from "./api";

afterEach(() => vi.unstubAllGlobals());

test("the service's own reason is shown as a sentence", () => {
  expect(explain(409, { detail: "This plan is already approved." })).toBe("This plan is already approved.");
  expect(explain(429, { detail: "You have reached the hourly upload limit" })).toMatch(/limit\.$/);
});

test("a stopped database, a refused sign-in and odd errors each say what to do", () => {
  expect(explain(503, { detail: "The ERP database is not available" })).toContain("switched off");
  expect(explain(401, { detail: "invalid token" })).toContain("Sign out");
  expect(explain(422, { detail: [{ loc: ["body"] }] })).toContain("Check it");
  expect(explain(500, null)).toContain("500");
});

test("a sleeping service is woken first, and work is sent only once", async () => {
  const calls: string[] = [];
  let knocks = 0;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${url}`);
    if (url.endsWith("/health") && ++knocks === 1) throw new TypeError("asleep");
    return url.endsWith("/health") ? Response.json({}) : Response.json({ detail: "Busy" }, { status: 503 });
  });
  await expect(api.upload(new Blob(["%PDF"], { type: "application/pdf" }))).rejects.toEqual(new ApiError(503, "Busy."));
  expect(calls).toEqual([
    "GET /api/invoices/health",
    "GET /api/invoices/health",
    "POST /api/invoices/invoices",
  ]);
});
