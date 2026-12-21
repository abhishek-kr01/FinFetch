"use client";

import Link from "next/link";
import { AskAi } from "@/components/ask-ai";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { AppShell } from "@/components/app-shell";
import {
  calculate,
  CalculatorInputError,
  calculatorKinds,
  type CalculatorCurrency,
  type CalculatorFigure,
  type CalculatorKind,
  type CalculatorResult,
} from "@/lib/api/calculators";
import {
  calculators,
  moneyField,
  validateCalculator,
  wholeNumber,
} from "@/lib/calculator-form";
import { comparisonHref } from "@/lib/comparison";
import { exploreHref, markets, type Market } from "@/lib/market";
import { emptyScreen, screenerHref } from "@/lib/screener";

type Snapshot = {
  data: CalculatorResult;
  revision: number;
  inputs: Record<string, string | number>;
};

export function Calculators({ market }: { market: Market }) {
  const [kind, setKind] = useState<CalculatorKind>("compound");
  const [currency, setCurrency] = useState<CalculatorCurrency>(
    markets[market].currency,
  );
  const tabsId = useId();
  const destination = `/explore/calculators?market=${market}`;

  return (
    <AppShell
      title="Explore"
      heading="Calculators"
      current="explore"
      destination={destination}
      searchMarket={market}
    >
      <div className="max-w-6xl min-w-0 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <nav
            aria-label="Explore tools"
            className="hidden flex-wrap gap-2 sm:flex"
          >
            <Link className="control" href={exploreHref({ market, q: "" })}>
              Directory
            </Link>
            <Link className="control" href={screenerHref(emptyScreen(market))}>
              Screener
            </Link>
            <Link className="control" href={comparisonHref(market)}>
              Compare
            </Link>
            <Link
              className="control bg-[var(--selected)] text-[var(--brand)]"
              aria-current="page"
              href={destination}
            >
              Calculators
            </Link>
          </nav>
          <fieldset className="min-w-0">
            <legend className="sr-only">Currency denomination</legend>
            <div className="flex flex-wrap gap-2">
              {(["USD", "INR"] as const).map((option) => (
                <label className="control selectable-control" key={option}>
                  <input
                    type="radio"
                    name="calculator-currency"
                    className="sr-only"
                    value={option}
                    checked={option === currency}
                    onChange={() => setCurrency(option)}
                  />
                  {option === currency && <span aria-hidden="true">✓</span>}
                  {option === "USD" ? "USD ($)" : "INR (₹)"}
                </label>
              ))}
            </div>
          </fieldset>
        </div>
        <p className="secondary-text text-sm">
          Estimate growth and investment returns using your own amounts.
        </p>
        <div
          role="tablist"
          aria-label="Select calculator"
          className="panel grid grid-cols-2 gap-2 p-2 sm:grid-cols-4"
        >
          {calculatorKinds.map((option, index) => (
            <button
              key={option}
              type="button"
              role="tab"
              id={`${tabsId}-${option}`}
              aria-selected={option === kind}
              aria-controls={`${tabsId}-panel-${option}`}
              tabIndex={option === kind ? 0 : -1}
              className={`control min-w-0 text-pretty ${option === kind ? "bg-[var(--selected)] text-[var(--brand)]" : ""}`}
              onClick={() => setKind(option)}
              onKeyDown={(event) => {
                const last = calculatorKinds.length - 1;
                const next = {
                  ArrowLeft: (index + last) % calculatorKinds.length,
                  ArrowRight: (index + 1) % calculatorKinds.length,
                  Home: 0,
                  End: last,
                }[event.key];
                const target =
                  next === undefined ? undefined : calculatorKinds[next];
                if (!target) return;
                event.preventDefault();
                setKind(target);
                document.getElementById(`${tabsId}-${target}`)?.focus();
              }}
            >
              {calculators[option].label}
            </button>
          ))}
        </div>
        {calculatorKinds.map((option) => (
          <section
            role="tabpanel"
            id={`${tabsId}-panel-${option}`}
            aria-labelledby={`${tabsId}-${option}`}
            key={option}
            hidden={option !== kind}
          >
            {option === kind && (
              <CalculatorForm kind={kind} currency={currency} />
            )}
          </section>
        ))}
      </div>
    </AppShell>
  );
}

function CalculatorForm({
  kind,
  currency,
}: {
  kind: CalculatorKind;
  currency: CalculatorCurrency;
}) {
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<{ text: string; retry: boolean }>();
  const [pending, setPending] = useState(false);
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [revision, setRevision] = useState(0);
  const active = useRef<AbortController | null>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const prefix = useId();
  const { label, fields } = calculators[kind];
  const stale =
    snapshot &&
    (snapshot.revision !== revision || snapshot.data.currency !== currency);

  useEffect(() => () => active.current?.abort(), []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (active.current) return;
    const { values, errors } = validateCalculator(
      kind,
      new FormData(event.currentTarget),
    );
    setErrors(errors);
    setFailure(undefined);
    const first = Object.keys(errors)[0];
    if (first) {
      requestAnimationFrame(() => {
        const field = formRef.current?.elements.namedItem(first);
        if (field instanceof HTMLElement) field.focus();
      });
      return;
    }
    const controller = new AbortController();
    active.current = controller;
    setPending(true);
    try {
      const data = await calculate(kind, currency, values, controller.signal);
      setSnapshot({ data, revision, inputs: { ...values, currency } });
    } catch (error) {
      if (!controller.signal.aborted) {
        setFailure(
          error instanceof CalculatorInputError
            ? { text: error.message, retry: false }
            : {
                text: "Calculation failed. Your entries are still here.",
                retry: true,
              },
        );
      }
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <div className="grid min-w-0 items-start gap-4 xl:grid-cols-2">
      <form
        ref={formRef}
        className="panel min-w-0 space-y-4 p-4 sm:p-6"
        noValidate
        onSubmit={(event) => void submit(event)}
        onChange={(event) => {
          setRevision((value) => value + 1);
          if (event.target instanceof HTMLInputElement) {
            const name = event.target.name;
            setErrors((current) => ({ ...current, [name]: "" }));
          }
        }}
      >
        <h2>{label}</h2>
        {kind === "cagr" && (
          <p className="secondary-text text-sm">Compound annual growth rate</p>
        )}
        {kind === "sip" && (
          <p className="secondary-text text-sm">Monthly investment plan</p>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          {fields.map((field, index) => {
            const id = `${prefix}-${field.name}`;
            const error = errors[field.name];
            const optional = field.type === "optional-amount";
            return (
              <div
                key={field.name}
                className={`min-w-0 space-y-1.5 ${index === 0 && kind !== "return" ? "sm:col-span-2" : ""}`}
              >
                <label htmlFor={id} className="block text-sm font-medium">
                  {field.label}
                  {moneyField(field) ? ` (${currency})` : ""}
                  {optional ? " · optional" : ""}
                </label>
                <input
                  type="text"
                  className="field tabular-nums"
                  id={id}
                  name={field.name}
                  required={!optional}
                  inputMode={wholeNumber(field) ? "numeric" : "decimal"}
                  autoComplete="off"
                  maxLength={24}
                  aria-invalid={error ? true : undefined}
                  aria-describedby={error ? `${id}-error` : undefined}
                />
                {error && (
                  <p id={`${id}-error`} className="text-sm text-[var(--error)]">
                    {error}
                  </p>
                )}
              </div>
            );
          })}
        </div>
        {kind === "compound" && (
          <fieldset>
            <legend className="mb-2 text-sm font-medium">
              Compounding frequency
            </legend>
            <div className="grid grid-cols-2 gap-2">
              {(["Monthly", "Annual"] as const).map((frequency) => (
                <label key={frequency} className="control selectable-control">
                  <input
                    className="sr-only"
                    type="radio"
                    name="frequency"
                    value={frequency.toLowerCase()}
                    defaultChecked={frequency === "Monthly"}
                  />
                  {frequency}
                </label>
              ))}
            </div>
          </fieldset>
        )}
        {kind === "return" && (
          <p className="secondary-text text-sm">
            Enter the ending value before the separate cash income and fees.
          </p>
        )}
        <button
          type="submit"
          className="control w-full"
          data-variant="primary"
          disabled={pending}
        >
          {pending ? "Calculating…" : "Calculate"}
        </button>
      </form>
      <section
        aria-label="Calculation result"
        aria-live="polite"
        tabIndex={0}
        className="panel min-w-0 space-y-4 p-4 sm:p-6"
      >
        {pending && <p className="secondary-text text-sm">Calculating…</p>}
        {failure && (
          <div className="space-y-2">
            <p className="text-sm text-[var(--error)]">{failure.text}</p>
            {failure.retry && (
              <button
                type="button"
                className="control"
                onClick={() => formRef.current?.requestSubmit()}
              >
                Retry
              </button>
            )}
          </div>
        )}
        {snapshot ? (
          <>
            {stale && (
              <p className="rounded-lg bg-[var(--warning-bg)] p-2 text-sm text-[var(--warning)]">
                Inputs changed. Press Calculate to update this result.
              </p>
            )}
            <Result data={snapshot.data} />
            {!stale && (
              <AskAi
                context={{ kind, inputs: snapshot.inputs }}
                question="Explain this hypothetical calculation and its assumptions."
                from={`/explore/calculators?market=${currency === "INR" ? "IN" : "US"}`}
              />
            )}
          </>
        ) : (
          !pending &&
          !failure && (
            <>
              <h2>Calculation result</h2>
              <p className="secondary-text text-sm">
                Enter values and press Calculate to see an estimate.
              </p>
            </>
          )
        )}
      </section>
    </div>
  );
}

function Result({ data }: { data: CalculatorResult }) {
  const { currency, primary, breakdown } = data;
  const primarySigned = data.kind === "return" || data.kind === "cagr";
  return (
    <>
      <p className="secondary-text text-sm">
        Calculated from your inputs · {currency}
      </p>
      <div className="space-y-1">
        <h2>{primary.label}</h2>
        <Figure
          figure={primary}
          currency={currency}
          signed={primarySigned}
          large
        />
      </div>
      {breakdown.length > 0 && (
        <dl className="grid gap-3 sm:grid-cols-2">
          {breakdown.map((figure, index) => (
            <div
              className="min-w-0 rounded-lg border border-[var(--divider)] bg-[var(--canvas)] p-3"
              key={figure.label}
            >
              <dt className="secondary-text text-sm">{figure.label}</dt>
              <dd>
                <Figure
                  figure={figure}
                  currency={currency}
                  signed={data.kind === "return" || index === 1}
                />
              </dd>
            </div>
          ))}
        </dl>
      )}
      <p className="secondary-text text-sm">{data.explanation}</p>
      <p className="secondary-text text-sm">{data.assumptions}</p>
    </>
  );
}

function Figure({
  figure,
  currency,
  signed,
  large = false,
}: {
  figure: CalculatorFigure;
  currency: CalculatorCurrency;
  signed: boolean;
  large?: boolean;
}) {
  const parts = new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", {
    style: figure.unit === "money" ? "currency" : "decimal",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
    roundingMode: "halfEven",
    signDisplay: signed ? "exceptZero" : "auto",
  }).formatToParts(figure.value as `${number}`);
  const sign = parts.find(
    ({ type }) => type === "minusSign" || type === "plusSign",
  )?.type;
  const formatted = parts.map(({ value }) => value).join("");
  return (
    <span
      className={`wrap-anywhere font-semibold tabular-nums ${large ? "text-2xl sm:text-[1.75rem]" : "text-sm"}`}
    >
      <span
        style={{
          color:
            sign === "plusSign"
              ? "var(--market-up)"
              : sign === "minusSign"
                ? "var(--market-down)"
                : undefined,
        }}
      >
        {formatted}
        {figure.unit === "percent" ? "%" : ""}
      </span>
      {signed && (
        <span className="secondary-text ml-2 text-sm font-medium">
          {sign === "plusSign"
            ? "Gain"
            : sign === "minusSign"
              ? "Loss"
              : "Unchanged"}
        </span>
      )}
    </span>
  );
}
