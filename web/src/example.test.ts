import { expect, test } from "vitest";
import { exampleOrders } from "./example";

test("the example's dates move with today, across a year end", () => {
  const rows = exampleOrders(new Date(2026, 11, 28)).split("\r\n");
  expect(rows[1]).toContain("01/01/2027");
  expect(new Set(rows.map((r) => r.split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/).length))).toEqual(new Set([12]));
});
