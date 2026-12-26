import type { CalculatorKind } from "@/lib/api/calculators";

type FieldType =
  | "amount"
  | "positive-amount"
  | "rate"
  | "years"
  | "whole-years"
  | "months"
  | "optional-amount";
type Field = { name: string; label: string; type: FieldType };
const maxAmount = 999_999_999_999.99;

export const calculators: Record<
  CalculatorKind,
  { label: string; fields: Field[] }
> = {
  compound: {
    label: "Compound interest",
    fields: [
      { name: "principal", label: "Starting amount", type: "positive-amount" },
      { name: "rate_percent", label: "Nominal annual rate (%)", type: "rate" },
      { name: "years", label: "Term (years)", type: "whole-years" },
    ],
  },
  cagr: {
    label: "CAGR",
    fields: [
      {
        name: "starting_value",
        label: "Starting value",
        type: "positive-amount",
      },
      { name: "ending_value", label: "Ending value", type: "amount" },
      { name: "years", label: "Term (years)", type: "years" },
    ],
  },
  sip: {
    label: "SIP",
    fields: [
      {
        name: "contribution",
        label: "Monthly contribution",
        type: "positive-amount",
      },
      {
        name: "rate_percent",
        label: "Expected nominal annual return (%)",
        type: "rate",
      },
      { name: "months", label: "Term (months)", type: "months" },
    ],
  },
  return: {
    label: "Investment return",
    fields: [
      { name: "initial_cost", label: "Initial cost", type: "positive-amount" },
      { name: "ending_value", label: "Ending value", type: "amount" },
      {
        name: "income",
        label: "Cash income or dividends",
        type: "optional-amount",
      },
      { name: "fees", label: "Fees", type: "optional-amount" },
    ],
  },
};

export const wholeNumber = (field: Field) =>
  field.type === "whole-years" || field.type === "months";
export const moneyField = (field: Field) => field.type.endsWith("amount");

function plainNumber(input: string): string | undefined {
  const normalized = input
    .trim()
    .replace(/^(-?)\./, (_, sign: string) => `${sign}0.`);
  if (/^-?[0-9]+(?:\.[0-9]+)?$/.test(normalized)) return normalized;
  if (
    /^-?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?$/.test(normalized) ||
    /^-?[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3}(?:\.[0-9]+)?$/.test(normalized)
  )
    return normalized.replaceAll(",", "");
}

export function validateCalculator(kind: CalculatorKind, form: FormData) {
  const values: Record<string, string | number> = {};
  const errors: Record<string, string> = {};
  for (const field of calculators[kind].fields) {
    const input = String(form.get(field.name) ?? "").trim();
    if (!input && field.type === "optional-amount") continue;
    const value = plainNumber(input);
    if (!value) {
      errors[field.name] = !input ? "Enter a value." : "Enter a valid number.";
      continue;
    }
    const number = Number(value);
    const [integer = "", fraction = ""] = value.replace(/^-/, "").split(".");
    if (integer.length > 12 || fraction.length > (moneyField(field) ? 2 : 4)) {
      errors[field.name] = moneyField(field)
        ? "Use up to 12 digits and 2 decimal places."
        : "Use up to 12 digits and 4 decimal places.";
    } else if (wholeNumber(field)) {
      const max = field.type === "months" ? 1200 : 100;
      if (!Number.isInteger(number) || number < 1 || number > max)
        errors[field.name] = `Enter a whole number from 1 to ${max}.`;
      else values[field.name] = number;
    } else if (field.type === "years" && (number < 0.01 || number > 100)) {
      errors[field.name] = "Enter a term from 0.01 to 100 years.";
    } else if (field.type === "rate" && (number < -100 || number > 100)) {
      errors[field.name] = "Enter an annual rate from −100% to 100%.";
    } else if (
      moneyField(field) &&
      (number < 0 ||
        number > maxAmount ||
        (field.type === "positive-amount" && number === 0))
    ) {
      errors[field.name] =
        field.type === "positive-amount"
          ? "Enter an amount greater than zero."
          : "Enter a nonnegative amount.";
    } else {
      values[field.name] = value;
    }
  }
  if (kind === "compound") values.frequency = String(form.get("frequency"));
  return { values, errors };
}
