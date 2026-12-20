import { z } from "zod";

export const calculatorKinds = ["compound", "cagr", "sip", "return"] as const;
export type CalculatorKind = (typeof calculatorKinds)[number];
export type CalculatorCurrency = "USD" | "INR";

const figure = z.object({
  label: z.string().min(1),
  value: z.string().regex(/^-?[0-9]+(?:\.[0-9]+)?$/),
  unit: z.enum(["money", "percent"]),
});
const result = z.object({
  kind: z.enum(calculatorKinds),
  currency: z.enum(["USD", "INR"]),
  formula_version: z.literal("1.0.0"),
  primary: figure,
  breakdown: z.array(figure).max(2),
  explanation: z.string().min(1),
  assumptions: z.string().min(1),
});

export type CalculatorResult = z.infer<typeof result>;
export type CalculatorFigure = z.infer<typeof figure>;

export class CalculatorInputError extends Error {}

const units = {
  compound: "money,money,money",
  cagr: "percent",
  sip: "money,money,money",
  return: "money,percent",
} satisfies Record<CalculatorKind, string>;

export async function calculate(
  kind: CalculatorKind,
  currency: CalculatorCurrency,
  values: Record<string, string | number>,
  signal: AbortSignal,
): Promise<CalculatorResult> {
  const response = await fetch(`/api/v1/calculators/${kind}`, {
    method: "POST",
    credentials: "omit",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...values, currency }),
    signal: AbortSignal.any([signal, AbortSignal.timeout(10_000)]),
  });
  if (response.status === 422) {
    const problem = z
      .object({ code: z.string() })
      .safeParse(await response.json());
    throw new CalculatorInputError(
      problem.data?.code === "calculation_range"
        ? "The result is outside the supported range. Adjust the values or term."
        : "Check the entered values and calculate again.",
    );
  }
  if (!response.ok) throw new Error("Calculation request failed.");
  const data = result.parse(await response.json());
  const receivedUnits = [data.primary, ...data.breakdown]
    .map(({ unit }) => unit)
    .join(",");
  if (
    data.kind !== kind ||
    data.currency !== currency ||
    receivedUnits !== units[kind]
  ) {
    throw new Error("Unexpected calculator result.");
  }
  return data;
}
