"use client";

import { useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useAccount } from "@/components/account/provider";
import { AppShell } from "@/components/app-shell";
import { AskAi } from "@/components/ask-ai";
import { MarketSelector } from "@/components/market-selector";
import { ScreenerResults } from "@/components/screener-results";
import { ScreenerSave } from "@/components/screener-save";
import { readScreenResults, ScreenerUnavailable } from "@/lib/api/screener";
import { dateText } from "@/lib/company-research";
import {
  exchangeNames,
  exploreHref,
  isExchange,
  markets,
  type Market,
} from "@/lib/market";
import {
  emptyScreen,
  screenFields,
  screenScale,
  screenSpec,
  screenerHref,
  shiftDecimal,
  type Field,
  type Operator,
  type ScreenSpec,
  type SortField,
} from "@/lib/screener";

const labels = {
  revenue: "Annual revenue",
  net_margin: "Net profit margin",
  operating_cash_flow: "Operating cash flow",
};
const operators = { gte: "At least", lte: "At most" };
const thresholdPattern = /^-?\d{1,13}(\.\d{1,6})?$/;
type FilterDraft = { op: Operator; value: string };
type Draft = Record<Field, FilterDraft>;

function units(field: Field, market: Market) {
  return field === "net_margin"
    ? "%"
    : market === "US"
      ? "USD millions"
      : "INR crore";
}

function initialDraft(spec: ScreenSpec): Draft {
  const draft: Draft = {
    revenue: { op: "gte", value: "" },
    net_margin: { op: "gte", value: "" },
    operating_cash_flow: { op: "gte", value: "" },
  };
  for (const predicate of spec.filters)
    draft[predicate.field] = {
      op: predicate.op,
      value: shiftDecimal(
        predicate.value,
        -screenScale(predicate.field, spec.market),
      ),
    };
  return draft;
}

function FilterField({
  field,
  market,
  value,
  update,
  invalid,
  disabled = false,
}: {
  field: Field;
  market: Market;
  value: FilterDraft;
  update: (value: FilterDraft) => void;
  invalid: boolean;
  disabled?: boolean;
}) {
  const id = `screen-${field}`;
  return (
    <fieldset className="min-w-0 space-y-2" disabled={disabled}>
      <legend className="secondary-text text-sm">{labels[field]}</legend>
      <div className="flex gap-2">
        <select
          className="field w-auto shrink-0"
          aria-label={`${labels[field]} operator`}
          value={value.op}
          onChange={(event) =>
            update({
              ...value,
              op: event.target.value === "lte" ? "lte" : "gte",
            })
          }
        >
          <option value="gte">At least</option>
          <option value="lte">At most</option>
        </select>
        <label className="sr-only" htmlFor={id}>
          {labels[field]} ({units(field, market)})
        </label>
        <input
          className="field"
          id={id}
          inputMode={field === "revenue" ? "decimal" : "text"}
          maxLength={21}
          placeholder={units(field, market)}
          value={value.value}
          aria-invalid={invalid}
          aria-describedby={invalid ? `${id}-error` : undefined}
          onChange={(event) => update({ ...value, value: event.target.value })}
        />
      </div>
      {invalid && (
        <p id={`${id}-error`} className="text-sm text-[var(--error)]">
          Enter a valid number with up to six decimal places.
        </p>
      )}
    </fieldset>
  );
}

export function Screener({ initial }: { initial: ScreenSpec }) {
  const context = useAccount(true).data;
  const [applied, setApplied] = useState(initial);
  const [draft, setDraft] = useState(() => initialDraft(initial));
  const [exchange, setExchange] = useState(initial.exchange);
  const [invalid, setInvalid] = useState<Field[]>([]);
  const [cashColumn, setCashColumn] = useState(false);
  const [advanced, setAdvanced] = useState(
    initial.filters.some(({ field }) => field !== "revenue"),
  );
  const advancedPanel = useRef<HTMLDetailsElement>(null);
  const feedback = useRef<HTMLParagraphElement>(null);
  const form = useRef<HTMLFormElement>(null);

  const query = useInfiniteQuery({
    queryKey: ["screen", applied],
    queryFn: ({ signal, pageParam }) =>
      readScreenResults(applied, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    gcTime: 0,
  });
  const pages = query.data?.pages ?? [];
  const page = pages[0];
  const reason = pages.find((result) => result.reason)?.reason;
  const rows = pages.flatMap((result) => result.items);
  const loading =
    query.isPending || (query.isFetching && !query.isFetchingNextPage);
  const rejected =
    new Set(rows.map(({ listing }) => listing.instrument_id)).size !==
    rows.length;
  const unavailable =
    query.error instanceof ScreenerUnavailable ||
    reason === "rights_unavailable" ||
    reason === "data_unavailable";
  const ready = Boolean(
    page && !loading && !reason && !query.isError && !rejected,
  );
  const changed =
    exchange !== applied.exchange ||
    JSON.stringify(draft) !== JSON.stringify(initialDraft(applied));

  function commit(spec: ScreenSpec, syncDraft = true) {
    setApplied(spec);
    if (syncDraft) {
      setExchange(spec.exchange);
      setDraft(initialDraft(spec));
      setInvalid([]);
    }
    window.history.replaceState(null, "", screenerHref(spec));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const errors = screenFields.filter(
      (field) =>
        draft[field].value.trim() &&
        !thresholdPattern.test(draft[field].value.trim()),
    );
    const filters = screenFields.flatMap((field) => {
      const { op, value } = draft[field];
      return value.trim() && !errors.includes(field)
        ? [
            {
              field,
              op,
              value: shiftDecimal(
                value.trim(),
                screenScale(field, applied.market),
              ),
            },
          ]
        : [];
    });
    const candidate = screenSpec.safeParse({ ...applied, exchange, filters });
    if (errors.length || !candidate.success) {
      const failed = errors.length
        ? errors
        : screenFields.filter((field) => draft[field].value.trim());
      setInvalid(failed);
      if (failed.some((field) => field !== "revenue")) {
        if (advancedPanel.current) advancedPanel.current.open = true;
        setAdvanced(true);
      }
      form.current
        ?.querySelector<HTMLInputElement>(`#screen-${failed[0]}`)
        ?.focus();
      return;
    }
    commit(candidate.data);
  }

  function changeMarket(market: Market) {
    const margin = draft.net_margin;
    const next = {
      ...emptyScreen(market),
      filters: applied.filters.filter(({ field }) => field === "net_margin"),
    };
    commit(next);
    setDraft({ ...initialDraft(next), net_margin: margin });
  }

  function sort(field: SortField) {
    const direction =
      applied.sort.field === field && applied.sort.direction === "asc"
        ? "desc"
        : "asc";
    commit({ ...applied, sort: { field, direction } }, false);
  }

  const filterSummary = applied.filters.map(({ field, op, value }) => ({
    field,
    label: `${labels[field]}: ${operators[op]} ${shiftDecimal(value, -screenScale(field, applied.market))} ${units(field, applied.market)}`,
  }));
  const resultMessage = loading
    ? "Loading results…"
    : unavailable
      ? "Annual fundamentals are unavailable for this market."
      : reason === "metric_unavailable"
        ? "Net profit margin is unavailable. Remove this filter or sort to continue."
        : query.isError || rejected
          ? "Couldn’t load results."
          : rows.length === 0
            ? "No listings match these filters."
            : `Showing ${rows.length} of ${page?.matched_count ?? rows.length} matches · ${page?.universe_size ?? rows.length} covered listings`;

  return (
    <AppShell
      title="Explore"
      heading="Screener"
      current="explore"
      searchMarket={applied.market}
      destination={screenerHref(applied)}
    >
      <div className="max-w-6xl min-w-0 space-y-5">
        <Link
          className="account-link"
          href={exploreHref({ market: applied.market, q: "" })}
        >
          Back to Explore
        </Link>
        <p className="secondary-text text-sm">
          Filter companies using annual reported fundamentals.
        </p>
        <div className="panel space-y-4 p-4">
          <form
            id="screen-filters"
            ref={form}
            className="space-y-4"
            onSubmit={submit}
          >
            <div className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-[max-content_1fr_1.4fr]">
              <MarketSelector value={applied.market} onChange={changeMarket} />
              <div className="space-y-2 text-sm">
                <label
                  htmlFor="screen-exchange"
                  className="secondary-text block"
                >
                  Exchange
                </label>
                <select
                  id="screen-exchange"
                  className="field"
                  value={exchange ?? ""}
                  onChange={(event) =>
                    setExchange(
                      isExchange(applied.market, event.target.value)
                        ? event.target.value
                        : null,
                    )
                  }
                >
                  <option value="">All exchanges</option>
                  {markets[applied.market].exchanges.map((venue) => (
                    <option key={venue} value={venue}>
                      {exchangeNames[venue]}
                    </option>
                  ))}
                </select>
              </div>
              <FilterField
                field="revenue"
                market={applied.market}
                value={draft.revenue}
                invalid={invalid.includes("revenue")}
                update={(revenue) => {
                  setDraft({ ...draft, revenue });
                  setInvalid(invalid.filter((field) => field !== "revenue"));
                }}
              />
            </div>
            <details
              ref={advancedPanel}
              open={advanced}
              onToggle={(event) => setAdvanced(event.currentTarget.open)}
              className="border-y border-[var(--divider)] py-2"
            >
              <summary className="control w-fit" data-variant="quiet">
                Advanced filters
              </summary>
              <div className="grid gap-4 pt-2 pb-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <FilterField
                    field="net_margin"
                    market={applied.market}
                    value={draft.net_margin}
                    invalid={invalid.includes("net_margin")}
                    disabled={
                      page?.margin_available === false &&
                      !applied.filters.some(
                        ({ field }) => field === "net_margin",
                      )
                    }
                    update={(net_margin) => {
                      setDraft({ ...draft, net_margin });
                      setInvalid(
                        invalid.filter((field) => field !== "net_margin"),
                      );
                    }}
                  />
                  <p className="secondary-text text-xs">
                    {page?.margin_available === false
                      ? "Net profit margin is currently unavailable."
                      : "The share of annual revenue kept as net profit."}
                  </p>
                </div>
                <div className="space-y-1">
                  <FilterField
                    field="operating_cash_flow"
                    market={applied.market}
                    value={draft.operating_cash_flow}
                    invalid={invalid.includes("operating_cash_flow")}
                    update={(operating_cash_flow) => {
                      setDraft({ ...draft, operating_cash_flow });
                      setInvalid(
                        invalid.filter(
                          (field) => field !== "operating_cash_flow",
                        ),
                      );
                    }}
                  />
                  <p className="secondary-text text-xs">
                    Cash generated by the company’s operations during the year.
                  </p>
                </div>
              </div>
            </details>
            {(applied.exchange || filterSummary.length > 0) && (
              <div
                className="flex flex-wrap items-center gap-2"
                aria-label="Applied filters"
              >
                <span className="secondary-text text-sm">Applied</span>
                {applied.exchange && (
                  <button
                    type="button"
                    className="control"
                    aria-label={`Remove exchange ${exchangeNames[applied.exchange]}`}
                    onClick={() => {
                      setExchange(null);
                      commit({ ...applied, exchange: null }, false);
                    }}
                  >
                    {exchangeNames[applied.exchange]}{" "}
                    <span aria-hidden="true">×</span>
                  </button>
                )}
                {filterSummary.map(({ field, label }) => (
                  <button
                    type="button"
                    key={field}
                    className="control max-w-full wrap-anywhere"
                    aria-label={`Remove ${labels[field]}`}
                    onClick={() => {
                      setDraft({ ...draft, [field]: { op: "gte", value: "" } });
                      setInvalid(invalid.filter((item) => item !== field));
                      commit(
                        {
                          ...applied,
                          filters: applied.filters.filter(
                            (item) => item.field !== field,
                          ),
                        },
                        false,
                      );
                    }}
                  >
                    {label} <span aria-hidden="true">×</span>
                  </button>
                ))}
              </div>
            )}
          </form>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              {changed ||
              applied.filters.length ||
              applied.exchange ||
              applied.sort.field !== "company" ||
              applied.sort.direction !== "asc" ? (
                <button
                  type="button"
                  className="control"
                  data-variant="quiet"
                  onClick={() => {
                    commit(emptyScreen(applied.market));
                    form.current
                      ?.querySelector<HTMLInputElement>("#screen-revenue")
                      ?.focus();
                  }}
                >
                  Reset filters
                </button>
              ) : null}
            </div>
            <div className="flex flex-wrap gap-2">
              <ScreenerSave
                key={context?.session_scope ?? "guest"}
                spec={applied}
                summary={[
                  markets[applied.market].name,
                  applied.exchange
                    ? exchangeNames[applied.exchange]
                    : "All exchanges",
                  ...filterSummary.map(({ label }) => label),
                ].join(" · ")}
                apply={(saved) => {
                  commit(saved);
                  setAdvanced(
                    saved.filters.some(({ field }) => field !== "revenue"),
                  );
                }}
                canSave={ready}
              />
              <button
                type="submit"
                form="screen-filters"
                className="control"
                data-variant="primary"
                disabled={!changed}
              >
                Apply filters
              </button>
            </div>
          </div>
          {changed && (
            <p className="secondary-text text-xs">
              Changes haven’t been applied.
            </p>
          )}
        </div>
        <section
          className="space-y-3"
          aria-labelledby="screen-results-heading"
          aria-busy={loading}
        >
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <h2 id="screen-results-heading">Results</h2>
            <p className="secondary-text text-sm">Synthetic example data</p>
          </div>
          <p
            role="status"
            className="secondary-text text-sm"
            tabIndex={-1}
            ref={feedback}
          >
            {resultMessage}
            {ready &&
              Boolean(page?.excluded_missing) &&
              ` · ${page?.excluded_missing} excluded due to missing filter values`}
            {ready &&
              rows.length > 0 &&
              ` · Sorted by ${applied.sort.field === "company" ? "company" : applied.sort.field === "period_end" ? "fiscal year-end" : labels[applied.sort.field].toLowerCase()}, ${applied.sort.direction === "asc" ? "ascending" : "descending"}`}
          </p>
          {ready && (
            <AskAi
              context={{ kind: "screener", spec: applied }}
              question="Which listings match these applied filters?"
              from={screenerHref(applied)}
            />
          )}
          {!loading && !unavailable && (query.isError || rejected) && (
            <button
              type="button"
              className="control"
              onClick={() => {
                feedback.current?.focus();
                void query.refetch();
              }}
            >
              Retry
            </button>
          )}
          {(reason === "metric_unavailable" ||
            (ready && rows.length === 0)) && (
            <button
              type="button"
              className="control"
              onClick={() => {
                commit(emptyScreen(applied.market));
                form.current
                  ?.querySelector<HTMLInputElement>("#screen-revenue")
                  ?.focus();
              }}
            >
              Clear filters
            </button>
          )}
          {ready && rows.length > 0 && (
            <>
              <ScreenerResults
                rows={rows}
                spec={applied}
                sort={sort}
                marginAvailable={Boolean(page?.margin_available)}
                cash={cashColumn}
                setCash={setCashColumn}
              />
              <p className="secondary-text text-xs">
                Annual periods as of {dateText.format(new Date(page!.as_of))} ·{" "}
                {applied.market === "US"
                  ? "Consolidated US GAAP"
                  : "Consolidated Ind AS"}{" "}
                · Values rounded for display
              </p>
              {query.hasNextPage && (
                <button
                  type="button"
                  className="control"
                  aria-disabled={query.isFetchingNextPage}
                  onClick={async () => {
                    if (query.isFetchingNextPage) return;
                    const next = await query.fetchNextPage();
                    if (!next.hasNextPage || next.isError)
                      feedback.current?.focus();
                  }}
                >
                  {query.isFetchingNextPage ? "Loading more…" : "Load more"}
                </button>
              )}
            </>
          )}
        </section>
      </div>
    </AppShell>
  );
}
