"use client";

import { useEffect, useRef, useState } from "react";
import {
  createChart,
  ColorType,
  LineSeries,
  type Time,
} from "lightweight-charts";
import { Dialog, Feedback, useAction } from "@/components/account/controls";
import type { AiRun, Presentation, Suggestion } from "@/lib/api/ai";

function EvidenceChart({ data }: { data: Presentation }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = host.current;
    if (!element) return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const chart = createChart(element, {
      autoSize: true,
      handleScroll: false,
      handleScale: false,
    });
    const series = chart.addSeries(LineSeries);
    const theme = () => {
      const computed = getComputedStyle(document.documentElement);
      const read = (name: string) =>
        computed.getPropertyValue(`--${name}`).trim();
      chart.applyOptions({
        layout: {
          background: { type: ColorType.Solid, color: read("surface") },
          textColor: read("muted"),
        },
        grid: {
          vertLines: { color: read("divider") },
          horzLines: { color: read("divider") },
        },
      });
      series.applyOptions({
        color: read("brand"),
        lastValueVisible: false,
        priceLineVisible: false,
      });
    };
    theme();
    series.setData(
      data.rows.map((row) => ({
        time: row.label as Time,
        value: Number(row.value),
      })),
    );
    chart.timeScale().fitContent();
    const resize = new ResizeObserver(() => chart.timeScale().fitContent());
    resize.observe(element);
    const observer = new MutationObserver(theme);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    media.addEventListener("change", theme);
    return () => {
      resize.disconnect();
      observer.disconnect();
      media.removeEventListener("change", theme);
      chart.remove();
    };
  }, [data]);
  return (
    <div
      ref={host}
      className="h-52 min-w-0 w-full"
      role="group"
      aria-label="Historical synthetic chart. Exact values are in the data table."
    />
  );
}

export function ResponseEvidence({ data }: { data: Presentation }) {
  const numbers = new Map(
    data.citations.map((item, index) => [item.id, index + 1]),
  );
  const table = (
    <div
      className="overflow-x-auto max-w-full"
      tabIndex={0}
      role="region"
      aria-label={`${data.title} values`}
    >
      <table className="w-full text-sm text-start border-collapse">
        <caption className="sr-only">{data.title}</caption>
        <thead>
          <tr className="border-b shell-divider">
            <th scope="col" className="p-2 text-start">
              Measure
            </th>
            <th scope="col" className="p-2 text-start">
              Value
            </th>
            <th scope="col" className="p-2 text-start">
              Scope / source
            </th>
          </tr>
        </thead>
        <tbody>
          {data.rows.map((row, index) => (
            <tr key={index} className="border-b shell-divider">
              <th scope="row" className="text-start p-2 font-medium">
                {row.label}
              </th>
              <td className="p-2 tabular-nums whitespace-nowrap">
                {row.value} {row.unit}
              </td>
              <td className="p-2 text-xs wrap-anywhere">
                {row.scope}{" "}
                {row.refs.map((ref) => `[${numbers.get(ref)}]`).join(" ")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
  const chart =
    data.kind === "chart" &&
    data.rows.every(
      (row) =>
        /^\d{4}-\d{2}-\d{2}$/.test(row.label) &&
        Number.isFinite(Number(row.value)),
    );
  return (
    <section className="space-y-3 min-w-0" aria-label="Structured evidence">
      <h3 className="text-base font-semibold wrap-anywhere">{data.title}</h3>
      {data.kind === "metric" && data.rows[0] ? (
        <div className="rounded-lg border shell-divider p-3 space-y-1">
          <p className="secondary-text text-sm">{data.rows[0].label}</p>
          <p className="text-2xl font-semibold tabular-nums wrap-anywhere">
            {data.rows[0].value} {data.rows[0].unit}
          </p>
          <p className="secondary-text text-xs wrap-anywhere">
            {data.rows[0].scope}{" "}
            {data.rows[0].refs.map((ref) => `[${numbers.get(ref)}]`).join(" ")}
          </p>
        </div>
      ) : chart ? (
        <>
          <p className="secondary-text text-xs">
            {data.rows[0]?.label} to {data.rows.at(-1)?.label} ·{" "}
            {data.rows[0]?.unit}
          </p>
          <EvidenceChart data={data} />
          <details>
            <summary className="cursor-pointer text-sm font-medium">
              View accessible chart data
            </summary>
            {table}
          </details>
        </>
      ) : data.rows.length > 0 ? (
        table
      ) : null}
      <details className="space-y-2" open={data.citations.length <= 4}>
        <summary className="text-sm font-medium cursor-pointer">
          Sources ({data.citations.length})
        </summary>
        <div className="flex flex-wrap gap-2 pt-2">
          {data.citations.map((item, index) => (
            <Dialog
              key={item.id}
              title={`Source ${index + 1}`}
              trigger={`Inspect source ${index + 1}`}
            >
              {(close) => (
                <>
                  <p className="font-medium wrap-anywhere">{item.label}</p>
                  <p className="secondary-text text-sm wrap-anywhere">
                    {item.details}
                  </p>
                  <button className="control" type="button" onClick={close}>
                    Close
                  </button>
                </>
              )}
            </Dialog>
          ))}
        </div>
      </details>
    </section>
  );
}

export function ResponseActions({
  run,
  enabled,
  followEnabled = enabled,
  exportText,
  save,
  follow,
}: {
  run: AiRun;
  enabled: boolean;
  followEnabled?: boolean;
  exportText: () => Promise<string>;
  save: () => Promise<void>;
  follow: (item: Suggestion) => Promise<void>;
}) {
  const action = useAction();
  const [notice, setNotice] = useState("");
  function download() {
    void action.run(async () => {
      const text = await exportText();
      const url = URL.createObjectURL(
        new Blob([text], { type: "text/plain;charset=utf-8" }),
      );
      const link = document.createElement("a");
      link.href = url;
      link.download = "finfetch-response.txt";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice("Export ready.");
    });
  }
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <button
          className="control"
          type="button"
          disabled={!enabled || !run.can_export || action.busy}
          onClick={() =>
            void action.run(async () => {
              await navigator.clipboard.writeText(await exportText());
              setNotice("Copied to clipboard.");
            })
          }
        >
          Copy
        </button>
        <button
          className="control"
          type="button"
          disabled={!enabled || (!run.can_save && !run.saved) || action.busy}
          onClick={() =>
            void action.run(async () => {
              await save();
              setNotice(run.saved ? "Response unsaved." : "Response saved.");
            })
          }
        >
          {run.saved ? "Unsave" : "Save"}
        </button>
        <button
          className="control"
          type="button"
          disabled={!enabled || !run.can_export || action.busy}
          onClick={download}
        >
          Export
        </button>
      </div>
      {!run.can_export && (
        <p className="secondary-text text-xs">
          Source permissions restrict copy and export.
        </p>
      )}
      <Feedback error>{action.error}</Feedback>
      {notice && (
        <p role="status" className="secondary-text text-sm">
          {notice}
        </p>
      )}
      {!!run.suggestions?.length && (
        <div className="space-y-2">
          <p className="text-sm font-medium">Follow-up questions</p>
          <div className="flex flex-wrap gap-2">
            {run.suggestions.map((item) => (
              <button
                className="control text-start wrap-anywhere"
                type="button"
                key={item.question}
                disabled={!followEnabled || action.busy}
                onClick={() => void action.run(() => follow(item))}
              >
                {item.question}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
