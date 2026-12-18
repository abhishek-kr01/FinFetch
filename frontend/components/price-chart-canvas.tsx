"use client";

import { useEffect, useRef } from "react";
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  createChart,
  createSeriesMarkers,
  HistogramSeries,
  LineSeries,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type SeriesMarker,
  type Time,
} from "lightweight-charts";
import type { ChartHistory, ChartPoint } from "@/lib/api/chart-history";

type Props = {
  points: ChartPoint[];
  actions: ChartHistory["actions"];
  mode: "line" | "candles";
  currency: string;
  selected: string | undefined;
  onSelect: (day: string) => void;
  onEventSelect: (day: string) => void;
};

export default function PriceChartCanvas({
  points,
  actions,
  mode,
  currency,
  selected,
  onSelect,
  onEventSelect,
}: Props) {
  const host = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const priceSeries = useRef(
    new Map<string, ISeriesApi<"Line"> | ISeriesApi<"Candlestick">>(),
  );
  const currentSelect = useRef(onSelect);
  const currentEventSelect = useRef(onEventSelect);
  useEffect(() => {
    currentSelect.current = onSelect;
    currentEventSelect.current = onEventSelect;
  }, [onSelect, onEventSelect]);
  useEffect(() => {
    if (!host.current) return;
    const element = host.current;
    const dark = window.matchMedia("(prefers-color-scheme: dark)");
    const root = document.documentElement;
    const seriesByDay = priceSeries.current;
    let chart: IChartApi | undefined;
    function render() {
      chart?.remove();
      seriesByDay.clear();
      const swatch = document.createElement("span");
      swatch.hidden = true;
      element.appendChild(swatch);
      const color = (token: string) => {
        swatch.style.color = `var(--${token})`;
        return getComputedStyle(swatch).color;
      };
      const c = {
        surface: color("surface"),
        text: color("muted"),
        grid: color("divider"),
        brand: color("brand"),
        up: color("market-up"),
        down: color("market-down"),
        info: color("info"),
        warning: color("warning"),
      };
      swatch.remove();
      const instance = createChart(element, {
        autoSize: true,
        crosshair: {
          mode: CrosshairMode.Normal,
          horzLine: { visible: false, labelVisible: false },
        },
        layout: {
          background: { type: ColorType.Solid, color: c.surface },
          textColor: c.text,
          attributionLogo: false,
        },
        grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
        rightPriceScale: { borderColor: c.grid },
        timeScale: { borderColor: c.grid, timeVisible: false },
        localization: {
          priceFormatter: (price: number) => `${price.toFixed(2)}`,
        },
        handleScroll: {
          mouseWheel: false,
          pressedMouseMove: true,
          horzTouchDrag: true,
          vertTouchDrag: false,
        },
        handleScale: {
          axisPressedMouseMove: true,
          mouseWheel: false,
          pinch: true,
        },
      });
      chart = instance;
      chartRef.current = instance;
      const days = points.filter((p) => p.status !== "closed");
      const baseline = instance.addSeries(LineSeries, {
        visible: false,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      baseline.setData(days.map((p) => ({ time: p.trading_date })));
      const markers: SeriesMarker<Time>[] = [];
      for (const p of days) {
        const events = actions.filter((a) => a.trading_date === p.trading_date);
        if (p.observation && events.length)
          markers.push({
            time: p.trading_date,
            position: "aboveBar",
            shape: "circle",
            color: c.warning,
            text: [
              ...new Set(events.map((a) => (a.kind === "split" ? "S" : "D"))),
            ].join("/"),
          });
      }
      if (mode === "candles") {
        const candles = instance.addSeries(CandlestickSeries, {
          upColor: c.up,
          downColor: c.down,
          borderVisible: false,
          wickUpColor: c.up,
          wickDownColor: c.down,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        candles.setData(
          days.map((p) =>
            p.observation
              ? {
                  time: p.trading_date,
                  open: Number(p.observation.open),
                  high: Number(p.observation.high),
                  low: Number(p.observation.low),
                  close: Number(p.observation.close),
                }
              : { time: p.trading_date },
          ),
        );
        for (const p of days) {
          if (p.observation) seriesByDay.set(p.trading_date, candles);
        }
        createSeriesMarkers(candles, markers);
      } else {
        // Separate contiguous segments so missing observations cannot be bridged.
        let segment: { time: string; value: number }[] = [];
        const flush = () => {
          if (!segment.length) return;
          const line = instance.addSeries(LineSeries, {
            color: c.brand,
            lineWidth: 2,
            priceLineVisible: false,
            lastValueVisible: false,
            pointMarkersVisible: segment.length === 1,
          });
          line.setData(segment);
          for (const p of segment) seriesByDay.set(p.time, line);
          createSeriesMarkers(
            line,
            markers.filter((m) => segment.some((p) => p.time === m.time)),
          );
          segment = [];
        };
        for (const p of days) {
          if (p.observation)
            segment.push({
              time: p.trading_date,
              value: Number(p.observation.close),
            });
          else flush();
        }
        flush();
      }
      if (days.some((p) => p.volume_exact !== null)) {
        const volume = instance.addSeries(HistogramSeries, {
          color: c.info,
          priceScaleId: "volume",
          priceFormat: { type: "volume" },
          priceLineVisible: false,
          lastValueVisible: false,
        });
        volume
          .priceScale()
          .applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
        instance
          .priceScale("right")
          .applyOptions({ scaleMargins: { top: 0.1, bottom: 0.24 } });
        volume.setData(
          days.map((p) =>
            p.volume_exact === null
              ? { time: p.trading_date }
              : { time: p.trading_date, value: Number(p.volume_exact) },
          ),
        );
      }
      const formulas = new Set(
        days.flatMap((p) =>
          p.studies.filter((s) => s.value !== null).map((s) => s.formula),
        ),
      );
      for (const formula of formulas) {
        const lower = formula === "rsi" || formula === "macd";
        const band =
          formula === "bollinger_upper" || formula === "bollinger_lower";
        let guidesAdded = false;
        let segment: { time: string; value: number }[] = [];
        const flush = () => {
          if (!segment.length) return;
          const study = instance.addSeries(
            LineSeries,
            {
              color: band ? c.warning : c.info,
              lineWidth: 2,
              lineStyle: band ? LineStyle.Dashed : LineStyle.Solid,
              priceLineVisible: false,
              lastValueVisible: false,
              pointMarkersVisible: segment.length === 1,
              ...(formula === "rsi"
                ? {
                    autoscaleInfoProvider: () => ({
                      priceRange: { minValue: 0, maxValue: 100 },
                    }),
                  }
                : {}),
            },
            lower ? 1 : 0,
          );
          study.setData(segment);
          if (formula === "rsi" && !guidesAdded) {
            for (const level of [30, 70])
              study.createPriceLine({
                price: level,
                color: c.text,
                lineWidth: 1,
                lineStyle: LineStyle.Dashed,
                axisLabelVisible: true,
                title: "",
              });
            guidesAdded = true;
          }
          segment = [];
        };
        for (const p of days) {
          const value = p.studies.find((s) => s.formula === formula)?.value;
          if (value != null)
            segment.push({ time: p.trading_date, value: Number(value) });
          else flush();
        }
        flush();
      }
      if (instance.panes().length > 1) {
        instance.panes()[0]?.setStretchFactor(3);
        instance.panes()[1]?.setStretchFactor(1);
      }
      instance.subscribeCrosshairMove((event) => {
        // Programmatic crosshair positioning and scale changes must preserve keyboard selection.
        if (!event.sourceEvent) return;
        if (typeof event.time === "string") currentSelect.current(event.time);
        else if (typeof event.time === "object")
          currentSelect.current(
            `${event.time.year}-${String(event.time.month).padStart(2, "0")}-${String(event.time.day).padStart(2, "0")}`,
          );
      });
      instance.subscribeClick((event) => {
        const time = event.time;
        const day =
          typeof time === "string"
            ? time
            : typeof time === "object"
              ? `${time.year}-${String(time.month).padStart(2, "0")}-${String(time.day).padStart(2, "0")}`
              : undefined;
        if (day && actions.some((action) => action.trading_date === day))
          currentEventSelect.current(day);
      });
      instance.timeScale().setVisibleLogicalRange({
        from: -0.5,
        to: Math.max(1, days.length - 0.5),
      });
    }
    render();
    const observer = new MutationObserver(render);
    observer.observe(root, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    dark.addEventListener("change", render);
    return () => {
      observer.disconnect();
      dark.removeEventListener("change", render);
      chart?.remove();
      chartRef.current = null;
      seriesByDay.clear();
    };
  }, [points, actions, mode]);
  useEffect(() => {
    const chart = chartRef.current;
    const observation = points.find(
      (p) => p.trading_date === selected,
    )?.observation;
    const series = selected ? priceSeries.current.get(selected) : undefined;
    if (chart && series && observation && selected)
      chart.setCrosshairPosition(Number(observation.close), selected, series);
    else chart?.clearCrosshairPosition();
  }, [selected, points, actions, mode]);

  function move(operation: "in" | "out" | "left" | "right" | "reset") {
    const scale = chartRef.current?.timeScale();
    if (!scale) return;
    const range = scale.getVisibleLogicalRange();
    if (!range || operation === "reset") {
      scale.setVisibleLogicalRange({
        from: -0.5,
        to: Math.max(
          1,
          points.filter((p) => p.status !== "closed").length - 0.5,
        ),
      });
      return;
    }
    const count = points.filter((p) => p.status !== "closed").length;
    const width = range.to - range.from;
    const center = (range.from + range.to) / 2;
    if (operation === "in" || operation === "out") {
      const half = Math.min(
        count / 2,
        Math.max(2, width * (operation === "in" ? 0.35 : 0.7)),
      );
      scale.setVisibleLogicalRange({
        from: Math.max(-0.5, Math.min(center - half, count - 2 * half)),
        to: Math.min(count - 0.5, Math.max(center + half, 2 * half - 0.5)),
      });
    } else {
      const from = Math.max(
        -0.5,
        Math.min(
          count - width - 0.5,
          range.from + (operation === "left" ? -1 : 1) * Math.max(1, width / 4),
        ),
      );
      scale.setVisibleLogicalRange({ from, to: from + width });
    }
  }
  return (
    <div className="space-y-2 min-w-0">
      <p className="secondary-text text-xs">
        Daily trading dates · Price ({currency}). Vertical guide selects a date;
        exact OHLCV is below.
      </p>
      <div
        ref={host}
        aria-hidden="true"
        className="h-[19rem] w-full min-w-0 overflow-hidden"
      />
      <div className="flex flex-wrap gap-2" aria-label="Chart viewport">
        {(
          [
            ["in", "Zoom in"],
            ["out", "Zoom out"],
            ["left", "Pan left"],
            ["right", "Pan right"],
            ["reset", "Reset"],
          ] as const
        ).map(([value, label]) => (
          <button
            type="button"
            className="control px-2 sm:px-3"
            key={value}
            disabled={points.filter((p) => p.status !== "closed").length < 2}
            onClick={() => move(value)}
          >
            {label}
          </button>
        ))}
      </div>
      <p className="secondary-text text-xs">
        TradingView Lightweight Charts™ © 2025 TradingView, Inc. ·{" "}
        <a className="account-link text-xs" href="https://www.tradingview.com/">
          TradingView
        </a>
      </p>
    </div>
  );
}
