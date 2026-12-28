import { expect, test } from "vitest";
import { dateInput, day, lookUp, plainDates, pounds, quantity, withSources } from "./format";

test("dates are the same day whatever the reader's time zone", () => {
  const now = Date.parse("2026-12-28");
  expect(day("2026-12-30", now)).toBe("30 Dec");
  expect(day("2027-01-04", now)).toBe("4 Jan");
  expect(day("2025-06-01", now)).toBe("1 Jun 2025");
  expect(day(null)).toBe("–");
  expect(day("not a date")).toBe("not a date");
});

test("dates inside an answer are made readable, and order numbers are left alone", () => {
  expect(plainDates("SO-104471 is due 2020-12-30.")).toBe("SO-104471 is due 30 Dec 2020.");
});

test("a date input can be moved across a year end", () => {
  expect(dateInput(4, new Date(2026, 11, 28, 23, 30))).toBe("2027-01-01");
});

test("money keeps its pennies and quantities lose their point nought", () => {
  expect(pounds("6932.88")).toBe("£6,932.88");
  expect(pounds(null)).toBe("–");
  expect(quantity("72.0")).toBe("72");
});

test("a look-up says which site and dates were used", () => {
  const raw = '{"start_date":"2026-11-30","end_date":"2026-12-28","group_by":"site","site":"LDS"}';
  const { title, facts } = lookUp("get_delivery_performance", raw);
  expect(title).toBe("Delivery performance");
  expect(facts.map((f) => f.replace(" 2026", ""))).toEqual(["from 30 Nov", "to 28 Dec", "by site", "Leeds"]);
});

test("a database query is kept whole, and odd arguments do not break the page", () => {
  expect(lookUp("query_erp", { sql: "SELECT 1" })).toEqual({ title: "Database query", facts: [], sql: "SELECT 1" });
  expect(lookUp("get_order", "{broken").facts).toEqual(["{broken"]);
  expect(lookUp("new_tool", null)).toEqual({ title: "new tool", facts: [], sql: undefined });
});

test("source marks are separated from the text", () => {
  expect(withSources("Within 48 hours [S1][S5].")).toEqual([
    "Within 48 hours ",
    { source: "S1" },
    { source: "S5" },
    ".",
  ]);
});
