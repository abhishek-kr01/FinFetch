import type { Market } from "@/lib/market";

export const sections = ["overview", "financials", "analysis"] as const;
export type CompanySection = (typeof sections)[number];
export const statements = {
  income: {
    label: "Income Statement",
    rows: { revenue: "Revenue", net_income: "Net income" },
  },
  balance: {
    label: "Balance Sheet",
    rows: {
      assets: "Total assets",
      liabilities: "Total liabilities",
      equity: "Total equity",
    },
  },
  "cash-flow": {
    label: "Cash Flow",
    rows: {
      operating_cash_flow: "Operating cash flow",
      investing_cash_flow: "Investing cash flow",
      financing_cash_flow: "Financing cash flow",
    },
  },
} as const;

export type StatementKind = keyof typeof statements;
export type Cadence = "annual" | "quarter";

export function companyHref(
  id: string,
  market: Market,
  section: CompanySection,
  statement?: StatementKind,
  cadence?: Cadence,
) {
  const query = new URLSearchParams({ market });
  if (section !== "overview") query.set("view", section);
  if (statement && statement !== "income") query.set("statement", statement);
  if (cadence === "quarter") query.set("period", cadence);
  return `/companies/${id}?${query}`;
}

export const dateText = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeZone: "UTC",
});

export function millions(value: string, currency: string) {
  // Shift the decimal point as text so even large values keep their exact precision.
  const negative = value.startsWith("-");
  const [integer = "", fraction = ""] = (
    negative ? value.slice(1) : value
  ).split(".");
  const digits = integer.padStart(7, "0");
  const scaled =
    `${negative ? "-" : ""}${digits.slice(0, -6)}.${digits.slice(-6)}${fraction}` as `${number}`;
  return new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(scaled);
}
