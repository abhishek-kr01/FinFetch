"use client";

import { useId } from "react";
import { markets, type Market } from "@/lib/market";

export function MarketSelector({
  value,
  onChange,
}: {
  value: Market;
  onChange: (market: Market) => void;
}) {
  const group = useId();
  return (
    <fieldset className="min-w-0">
      <legend className="secondary-text mb-2 text-[0.8125rem] leading-[1.125rem]">
        Market
      </legend>
      <div className="flex flex-wrap gap-2">
        {(["US", "IN"] as const).map((market) => (
          <label key={market} className="control selectable-control min-w-20">
            <input
              className="sr-only"
              name={group}
              type="radio"
              value={market}
              checked={value === market}
              onChange={() => onChange(market)}
            />
            {value === market && <span aria-hidden="true">✓</span>}
            {markets[market].label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
