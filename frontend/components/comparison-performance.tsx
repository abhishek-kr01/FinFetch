"use client";

import { useEffect, useRef } from "react";
import {
  createChart,
  ColorType,
  LineSeries,
  LineStyle,
  type IChartApi,
} from "lightweight-charts";
import type { ComparisonColumn, Performance } from "@/lib/api/comparison";
import { exchangeNames } from "@/lib/market";
import { shiftDecimal } from "@/lib/screener";
import { comparisonDate } from "@/components/comparison-table";

const tokens = ["brand", "info", "warning", "market-up", "market-down"];
const styles = [
  LineStyle.Solid,
  LineStyle.Dashed,
  LineStyle.Dotted,
  LineStyle.LargeDashed,
  LineStyle.SparseDotted,
];
const percentFormat = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  signDisplay: "exceptZero",
});
const percent = (value: string) =>
  `${percentFormat.format(shiftDecimal(value, 2) as `${number}`)}%`;

function PerformanceChart({ data }: { data: Performance }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!host.current) return;
    const element = host.current;
    const root = document.documentElement;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    let chart: IChartApi | undefined;
    function render() {
      chart?.remove();
      const swatch = document.createElement("span");
      swatch.hidden = true;
      element.appendChild(swatch);
      const color = (token: string) => {
        swatch.style.color = `var(--${token})`;
        return getComputedStyle(swatch).color;
      };
      const palette = tokens.map(color),
        surface = color("surface"),
        muted = color("muted"),
        divider = color("divider");
      swatch.remove();
      chart = createChart(element, {
        autoSize: true,
        layout: {
          background: { type: ColorType.Solid, color: surface },
          textColor: muted,
          attributionLogo: true,
        },
        grid: { vertLines: { color: divider }, horzLines: { color: divider } },
        handleScroll: false,
        handleScale: false,
        timeScale: { timeVisible: false },
      });
      data.series.forEach((series, index) => {
        const line = chart!.addSeries(LineSeries, {
          color: palette[index],
          lineStyle: styles[index],
          lineWidth: 2,
          lastValueVisible: false,
          priceLineVisible: false,
          priceFormat: {
            type: "custom",
            minMove: 0.01,
            formatter: (value: number) => `${value.toFixed(2)}%`,
          },
        });
        line.setData(
          series.points.map((point) => ({
            time: point.session,
            value: Number(shiftDecimal(point.value, 2)),
          })),
        );
      });
      chart.timeScale().fitContent();
    }
    render();
    const observer = new MutationObserver(render);
    observer.observe(root, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    media.addEventListener("change", render);
    return () => {
      chart?.remove();
      observer.disconnect();
      media.removeEventListener("change", render);
    };
  }, [data]);
  return (
    <div
      ref={host}
      className="h-60 w-full min-w-0"
      role="group"
      aria-label="Historical price-return chart"
    />
  );
}

export function ComparisonPerformance({
  data,
  columns,
}: {
  data: Performance;
  columns: ComparisonColumn[];
}) {
  if (!data.series.length || !data.start || !data.through)
    return (
      <p className="secondary-text text-sm" role="status">
        Performance chart unavailable. Insufficient overlapping price history or
        source permissions for the selected listings.
      </p>
    );
  const names = data.series.map((series) => {
    const listing = columns.find(
      (column) => column.selection.instrument_id === series.instrument_id,
    )?.listing;
    return listing
      ? `${listing.symbol} · ${exchangeNames[listing.exchange_mic]}`
      : "Unavailable";
  });
  return (
    <div className="space-y-3 min-w-0">
      <p className="secondary-text text-sm">
        {comparisonDate(data.start)} – {comparisonDate(data.through)} ·
        Split-adjusted price return from the common start date · Local
        currencies
      </p>
      <p className="secondary-text text-xs">
        Percentage price return excludes dividend income and currency
        conversion.
      </p>
      <ul
        className="flex flex-wrap gap-x-4 gap-y-2 text-sm"
        aria-label="End-of-range price returns"
      >
        {data.series.map((series, index) => (
          <li key={series.instrument_id} className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className="inline-block w-5 border-t-2"
              style={{
                borderColor: `var(--${tokens[index]})`,
                borderTopStyle:
                  index === 0 ? "solid" : index % 2 ? "dashed" : "dotted",
              }}
            />
            {names[index]} ({series.currency}){" "}
            {percent(series.points.at(-1)!.value)}
          </li>
        ))}
      </ul>
      <PerformanceChart data={data} />
      <details>
        <summary className="control w-fit" data-variant="quiet">
          Performance values and sources
        </summary>
        <div
          role="region"
          tabIndex={0}
          aria-label="Historical price returns"
          className="panel table-scroll relative mt-2"
        >
          <table className="w-full min-w-96 text-sm text-left tabular-nums">
            <thead>
              <tr>
                <th scope="col" className="p-2">
                  Date
                </th>
                {names.map((name, index) => (
                  <th
                    scope="col"
                    key={data.series[index]!.instrument_id}
                    className="p-2"
                  >
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.series[0]?.points.map((point, index) => (
                <tr
                  key={point.session}
                  className="border-t border-[var(--divider)]"
                >
                  <th scope="row" className="p-2">
                    {comparisonDate(point.session)}
                  </th>
                  {data.series.map((series) => (
                    <td key={series.instrument_id} className="p-2">
                      {percent(series.points[index]!.value)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ul className="secondary-text mt-2 text-xs space-y-1">
          {data.series.map((series, index) => (
            <li key={series.instrument_id}>
              {names[index]} · {series.currency} ·{" "}
              {[
                ...new Set(
                  series.points.map((point) => point.source.source_ref),
                ),
              ].join(", ")}
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}
