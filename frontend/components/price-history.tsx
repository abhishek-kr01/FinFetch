"use client";

import { useMemo, useRef, useState, type ReactNode } from "react";
import dynamic from "next/dynamic";
import { useQuery } from "@tanstack/react-query";
import { AskAi } from "@/components/ask-ai";
import { companyHref } from "@/lib/company-research";
import {
  readChartHistory,
  type Basis,
  type ChartPoint,
  type Oscillator,
  type PriceStudy,
} from "@/lib/api/chart-history";
import type { Listing } from "@/lib/api/catalog";
import { markets } from "@/lib/market";

const Canvas = dynamic(() => import("./price-chart-canvas"), {
  ssr: false,
  loading: () => <p className="secondary-text">Loading chart…</p>,
});
const rangeDays = { "1W": 7, "1M": 30, All: 366 } as const;
type Range = keyof typeof rangeDays;
const priceLabels = {
  none: "None",
  sma: "SMA 20",
  ema: "EMA 20",
  bollinger: "Bollinger Bands 20",
};
const oscillatorLabels = {
  none: "None",
  rsi: "Wilder RSI 14",
  macd: "MACD 12/26 line",
};
const formulaLabels = {
  ...priceLabels,
  ...oscillatorLabels,
  bollinger_lower: "Lower band",
  bollinger_upper: "Upper band",
  price_change: "Daily change",
};
const statusLabel = {
  observed: "Observed",
  missing: "Missing session",
  unknown: "Calendar unknown",
  closed: "Market closed",
};
const exact = (value: string | null | undefined) =>
  value == null
    ? "Unavailable"
    : value.includes(".")
      ? value.replace(/0+$/, "").replace(/\.$/, "")
      : value;
const dateLabel = (day: string) =>
  new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(new Date(`${day}T00:00:00Z`));

function SessionValues({
  point,
  currency,
  study,
}: {
  point: ChartPoint;
  currency: string;
  study: PriceStudy;
}) {
  const bar = point.observation;
  return (
    <div aria-live="polite" aria-atomic="true" className="space-y-2">
      <p className="font-medium tabular-nums">
        {dateLabel(point.trading_date)} · {statusLabel[point.status]}
      </p>
      {!bar && (
        <p className="secondary-text text-sm">
          No price observation for this date.
        </p>
      )}
      {bar && (
        <>
          <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-sm tabular-nums sm:grid-cols-5">
            {(
              [
                ["Open", bar.open],
                ["High", bar.high],
                ["Low", bar.low],
                ["Close", bar.close],
                ["Volume", point.volume_exact],
              ] as const
            ).map(([label, value]) => (
              <div key={label}>
                <dt className="secondary-text">{label}</dt>
                <dd className="break-all font-medium">
                  {exact(value)}
                  {label !== "Volume" ? ` ${currency}` : ""}
                </dd>
              </div>
            ))}
          </dl>
          {point.change?.value != null && (
            <p className="text-sm">
              Daily change {Number(point.change.value) > 0 ? "+" : ""}
              {Number(point.change.value).toFixed(2)}%{" "}
              {Number(point.change.value) > 0
                ? "Up"
                : Number(point.change.value) < 0
                  ? "Down"
                  : "Unchanged"}
            </p>
          )}
          {point.studies.map((s) => (
            <p key={s.formula} className="text-sm tabular-nums">
              {s.formula === "sma" && study === "bollinger"
                ? "Bollinger midline"
                : formulaLabels[s.formula]}{" "}
              ·{" "}
              {s.value == null
                ? "Insufficient compatible history"
                : `${Number(s.value).toFixed(4)} ${s.unit === "currency" ? currency : "(index)"}`}
            </p>
          ))}
          <p className="secondary-text text-xs break-all">
            Source: FinFetch synthetic fixture · revision {bar.source.revision}{" "}
            · {bar.source.source_ref}
          </p>
        </>
      )}
    </div>
  );
}

export function PriceHistory({
  row,
  fallback,
}: {
  row: Listing;
  fallback: ReactNode;
}) {
  const [basis, setBasis] = useState<Basis>("split_adjusted");
  const [study, setStudy] = useState<PriceStudy>("none");
  const [oscillator, setOscillator] = useState<Oscillator>("none");
  const [mode, setMode] = useState<"line" | "candles">("line");
  const [range, setRange] = useState<Range>("1M");
  const [selected, setSelected] = useState<string | null>(null);
  const [eventDate, setEventDate] = useState<string | null>(null);
  const eventButtons = useRef(new Map<string, HTMLButtonElement>());
  const eventDisclosure = useRef<HTMLDetailsElement>(null);
  const query = useQuery({
    queryKey: [
      "research",
      "synthetic",
      "chart",
      row.market,
      row.instrument_id,
      basis,
      "none",
      "none",
    ],
    queryFn: ({ signal }) =>
      readChartHistory(row, basis, "none", "none", signal),
    gcTime: 0,
  });
  const base = query.isError || query.isFetching ? null : query.data;
  const wantsStudies = study !== "none" || oscillator !== "none";
  const canStudy = Boolean(
    base &&
    !base.reason &&
    !base.calculation_reason &&
    base.points.some((point) => point.observation),
  );
  const optional = useQuery({
    queryKey: [
      "research",
      "synthetic",
      "chart",
      row.market,
      row.instrument_id,
      basis,
      study,
      oscillator,
      query.dataUpdatedAt,
    ],
    queryFn: ({ signal }) =>
      readChartHistory(row, basis, study, oscillator, signal),
    enabled: canStudy && wantsStudies,
    gcTime: 0,
  });
  const candidate =
    canStudy && wantsStudies && !optional.isFetching && !optional.isError
      ? optional.data
      : undefined;
  // The latest base snapshot is authoritative. An optional response may deny
  // access, or supply studies only for the identical authorized observations.
  const matchesBase = Boolean(
    base &&
    candidate &&
    candidate.as_of === base.as_of &&
    candidate.start === base.start &&
    candidate.through === base.through &&
    JSON.stringify(
      candidate.points.map(
        ({ trading_date, status, observation, volume_exact }) => ({
          trading_date,
          status,
          observation,
          volume_exact,
        }),
      ),
    ) ===
      JSON.stringify(
        base.points.map(
          ({ trading_date, status, observation, volume_exact }) => ({
            trading_date,
            status,
            observation,
            volume_exact,
          }),
        ),
      ) &&
    JSON.stringify(candidate.actions) === JSON.stringify(base.actions),
  );
  const history =
    candidate === null || candidate?.reason || candidate?.calculation_reason
      ? candidate
      : matchesBase
        ? candidate
        : base;
  const points = useMemo(() => {
    if (!history) return [];
    const start = new Date(`${history.through}T00:00:00Z`);
    start.setUTCDate(start.getUTCDate() - rangeDays[range] + 1);
    return history.points.filter(
      (p) => p.trading_date >= start.toISOString().slice(0, 10),
    );
  }, [history, range]);
  const sessions = points.filter((p) => p.status !== "closed");
  const latest = points.findLast((p) => p.observation !== null);
  const active = sessions.find((p) => p.trading_date === selected) ?? latest;
  const index = active ? sessions.indexOf(active) : -1;
  const actions = history?.actions ?? [];
  const basisLabel = basis === "raw" ? "Unadjusted" : "Split-adjusted";
  const eventDays = Array.from(
    new Set(
      actions
        .filter((a) => points.some((p) => p.trading_date === a.trading_date))
        .map((a) => a.trading_date),
    ),
  );
  const selectedEvent = eventDays.includes(eventDate ?? "") ? eventDate : null;
  function inspectEvent(day: string) {
    setSelected(day);
    setEventDate(day);
    if (eventDisclosure.current) eventDisclosure.current.open = true;
  }
  function dismissEvent(day: string) {
    setEventDate(null);
    eventButtons.current.get(day)?.focus();
  }
  const formatTime = (at: string) =>
    new Intl.DateTimeFormat("en-GB", {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: markets[row.market].timezone,
    }).format(new Date(at));
  return (
    <section
      aria-labelledby="price-history"
      className="panel min-w-0 space-y-4 p-4 sm:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="price-history">Price history</h2>
        <div className="flex flex-wrap items-start gap-2">
          {history && points[0] && latest && !query.isFetching && (
            <AskAi
              context={{
                kind: "chart",
                market: row.market,
                instrument_id: row.instrument_id,
                start: points[0].trading_date,
                through: history.through,
                adjustment: history.adjustment,
              }}
              question="Summarize the historical closing prices in this chart."
              from={companyHref(row.instrument_id, row.market, "overview")}
            />
          )}
          <button
            type="button"
            className="control"
            disabled={query.isFetching}
            onClick={() => void query.refetch()}
          >
            Refresh history
          </button>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-sm font-medium">
          Price basis{" "}
          <select
            className="field mt-1"
            value={basis}
            onChange={(event) => {
              setBasis(event.target.value as Basis);
              setStudy("none");
              setOscillator("none");
              setSelected(null);
              setEventDate(null);
            }}
          >
            <option value="split_adjusted">Split-adjusted</option>
            <option value="raw">Unadjusted</option>
          </select>
        </label>
        <div
          role="group"
          aria-label="Chart type"
          className="flex flex-wrap gap-1 self-end"
        >
          {(
            [
              ["line", "Line"],
              ["candles", "Candles"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              className="control"
              aria-pressed={mode === value}
              data-variant={mode === value ? "primary" : undefined}
              onClick={() => setMode(value)}
            >
              {label}
            </button>
          ))}
        </div>
        <div
          role="group"
          aria-label="History range"
          className="flex flex-wrap gap-1 self-end"
        >
          {(Object.keys(rangeDays) as Range[]).map((value) => (
            <button
              key={value}
              type="button"
              className="control"
              aria-pressed={range === value}
              data-variant={range === value ? "primary" : undefined}
              onClick={() => {
                setRange(value);
                setSelected(null);
                setEventDate(null);
              }}
            >
              {value}
            </button>
          ))}
        </div>
      </div>
      {!latest || !history ? (
        <div className="space-y-2">
          {!query.isFetching &&
            !history?.reason?.includes("rights") &&
            candidate !== null &&
            fallback}
          <p className="secondary-text" aria-live="polite">
            {query.isFetching
              ? "Loading price history…"
              : query.isError
                ? "Couldn’t load price history."
                : "Price history unavailable."}
          </p>
          {query.isError && (
            <button
              type="button"
              className="control"
              onClick={() => void query.refetch()}
            >
              Retry history
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="space-y-1">
            <p className="text-xl font-semibold tabular-nums">
              {exact(latest.observation?.close)} {row.currency}
            </p>
            <p className="secondary-text text-sm">
              Synthetic historical data · {basisLabel} · {row.exchange_mic} ·
              Last observation{" "}
              <time dateTime={latest.observation!.ends_at}>
                {formatTime(latest.observation!.ends_at)}
              </time>{" "}
              ({markets[row.market].timezone}) · FinFetch fixture
            </p>
            {points.some(
              (p) =>
                p.trading_date > latest.trading_date &&
                (p.status === "missing" || p.status === "unknown"),
            ) && (
              <p className="secondary-text text-sm" data-freshness="stale">
                Stale historical close
              </p>
            )}
            {points.some(
              (p) => p.status === "missing" || p.status === "unknown",
            ) && (
              <p className="secondary-text text-sm">
                Partial history. Missing or unknown sessions have no price;
                market closures are listed in the data table.
              </p>
            )}
          </div>
          {history.study !== "none" && (
            <p className="secondary-text text-sm">
              Price overlay · {priceLabels[history.study]} ({row.currency})
              {history.study === "bollinger" &&
                " · Solid midline, dashed upper and lower bands"}
            </p>
          )}
          {history.oscillator !== "none" && (
            <p className="secondary-text text-sm">
              Lower pane · {oscillatorLabels[history.oscillator]} (
              {history.oscillator === "rsi" ? "0–100" : row.currency})
              {history.oscillator === "rsi" && " · 30/70 reference guides"}
            </p>
          )}
          <Canvas
            points={points}
            actions={actions}
            mode={mode}
            currency={row.currency}
            selected={active?.trading_date}
            onSelect={setSelected}
            onEventSelect={inspectEvent}
          />
          <div className="space-y-2">
            <div
              className="flex flex-wrap gap-2"
              role="group"
              aria-label="Select trading session"
            >
              <button
                type="button"
                className="control"
                disabled={index <= 0}
                onClick={() =>
                  setSelected(sessions[index - 1]?.trading_date ?? null)
                }
              >
                ← Previous session
              </button>
              <button
                type="button"
                className="control"
                disabled={index < 0 || index >= sessions.length - 1}
                onClick={() =>
                  setSelected(sessions[index + 1]?.trading_date ?? null)
                }
              >
                Next session →
              </button>
            </div>
            {active && (
              <SessionValues
                point={active}
                currency={row.currency}
                study={history.study}
              />
            )}
          </div>
          {!points.some((p) => p.volume_exact !== null) && (
            <p className="secondary-text text-sm">
              Volume unavailable for this price basis.
            </p>
          )}
          <details className="border-t border-[var(--divider)] pt-2">
            <summary className="min-h-11 cursor-pointer py-3 font-medium">
              Indicators{" "}
              {study !== "none" || oscillator !== "none" ? "· Active" : ""}
            </summary>
            {wantsStudies && optional.isFetching && (
              <p role="status" className="secondary-text text-sm">
                Loading indicators…
              </p>
            )}
            {wantsStudies &&
              (optional.isError ||
                optional.data === null ||
                (candidate &&
                  !matchesBase &&
                  !candidate.reason &&
                  !candidate.calculation_reason)) && (
                <p className="secondary-text text-sm">
                  Indicators unavailable.{" "}
                  <button
                    className="control"
                    type="button"
                    onClick={() => void query.refetch()}
                  >
                    Retry indicators
                  </button>
                </p>
              )}
            {history.calculation_reason ? (
              <p className="secondary-text text-sm">
                {history.calculation_reason === "split_adjusted_required"
                  ? "Select split-adjusted prices to use indicators."
                  : "Indicator calculation permission is unavailable."}
              </p>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-sm font-medium">
                  Price overlay
                  <select
                    className="field mt-1"
                    value={study}
                    onChange={(e) => setStudy(e.target.value as PriceStudy)}
                  >
                    {Object.entries(priceLabels).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="text-sm font-medium">
                  Separate indicator
                  <select
                    className="field mt-1"
                    value={oscillator}
                    onChange={(e) =>
                      setOscillator(e.target.value as Oscillator)
                    }
                  >
                    {Object.entries(oscillatorLabels).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                <p className="secondary-text text-sm sm:col-span-2">
                  Daily split-adjusted closes · Formula version 1.0.0 · FinFetch
                  fixture. SMA/EMA/Bollinger require 20 closes; Bollinger uses
                  population standard deviation ×2. Wilder RSI requires 15
                  closes (0–100); MACD line requires 26 closes ({row.currency}).
                  Gaps reset calculation history.
                </p>
              </div>
            )}
          </details>
          {eventDays.length > 0 && (
            <details
              ref={eventDisclosure}
              className="border-t border-[var(--divider)] pt-2"
            >
              <summary className="min-h-11 cursor-pointer py-3 font-medium">
                Corporate actions ({eventDays.length}{" "}
                {eventDays.length === 1 ? "date" : "dates"})
              </summary>
              <p className="secondary-text text-sm">
                S = split · D = cash dividend. Event markers appear on eligible
                observed sessions; events without prices remain listed below.
              </p>
              <ul className="space-y-3 pt-3">
                {eventDays.map((day) => (
                  <li key={day}>
                    <button
                      type="button"
                      className="control"
                      aria-expanded={selectedEvent === day}
                      ref={(button) => {
                        if (button) eventButtons.current.set(day, button);
                        else eventButtons.current.delete(day);
                      }}
                      onClick={() => inspectEvent(day)}
                    >
                      {dateLabel(day)} ·{" "}
                      {actions
                        .filter((a) => a.trading_date === day)
                        .map((a) => (a.kind === "split" ? "Split" : "Dividend"))
                        .join(" / ")}
                    </button>
                    {selectedEvent === day && (
                      <div
                        className="mt-2 rounded-lg border border-[var(--divider)] p-3"
                        role="region"
                        aria-label={`Events on ${dateLabel(day)}`}
                      >
                        {actions
                          .filter((a) => a.trading_date === day)
                          .map((a) => (
                            <div
                              key={a.event_id}
                              className="space-y-1 py-2 text-sm"
                            >
                              <p className="font-medium">
                                {a.kind === "split"
                                  ? `Split factor ${exact(a.factor_or_amount)}:1`
                                  : `Cash dividend ${exact(a.factor_or_amount)} ${a.currency}`}
                              </p>
                              <p className="secondary-text">
                                Ex-date {dateLabel(a.ex_date)} · Effective{" "}
                                {dateLabel(a.effective_date)} · Synthetic
                                source, revision {a.source.revision}
                              </p>
                              <p className="secondary-text break-all">
                                {a.source.source_ref}
                              </p>
                            </div>
                          ))}
                        <button
                          className="control"
                          type="button"
                          onClick={() => dismissEvent(day)}
                        >
                          Dismiss event details
                        </button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </details>
          )}
          <details className="border-t border-[var(--divider)] pt-2">
            <summary className="min-h-11 cursor-pointer py-3 font-medium">
              View data table (OHLCV)
            </summary>
            <div
              className="overflow-x-auto"
              tabIndex={0}
              role="region"
              aria-label="Historical OHLCV table"
            >
              <table className="data-table w-full text-sm tabular-nums">
                <caption className="text-left secondary-text">
                  {basisLabel} · {row.currency} · {markets[row.market].timezone}
                </caption>
                <thead>
                  <tr>
                    {[
                      "Date",
                      "Status",
                      "Open",
                      "High",
                      "Low",
                      "Close",
                      "Volume",
                    ].map((h) => (
                      <th
                        key={h}
                        scope="col"
                        className="whitespace-nowrap p-2 text-left"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[...points].reverse().map((p) => (
                    <tr key={p.trading_date}>
                      <th
                        scope="row"
                        className="whitespace-nowrap p-2 text-left"
                      >
                        {dateLabel(p.trading_date)}
                      </th>
                      <td className="whitespace-nowrap p-2">
                        {statusLabel[p.status]}
                      </td>
                      {[
                        p.observation?.open,
                        p.observation?.high,
                        p.observation?.low,
                        p.observation?.close,
                        p.volume_exact,
                      ].map((value, i) => (
                        <td
                          key={i}
                          className="whitespace-nowrap p-2 text-right"
                        >
                          {exact(value)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  );
}
