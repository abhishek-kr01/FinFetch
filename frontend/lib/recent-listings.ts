import { z } from "zod";
import type { Market } from "@/lib/market";

const recentLimit = 3;
const ids = z.array(z.uuid()).max(recentLimit);

function key(market: Market, scope: string) {
  return `finfetch-recent:synthetic:${market}:${scope}`;
}

export function recentListings(market: Market, scope: string): string[] {
  try {
    const parsed = ids.safeParse(
      JSON.parse(sessionStorage.getItem(key(market, scope)) ?? "[]"),
    );
    return parsed.success ? [...new Set(parsed.data)] : [];
  } catch {
    return [];
  }
}

export function rememberListing(market: Market, scope: string, id: string) {
  try {
    const prior = recentListings(market, scope);
    sessionStorage.setItem(
      key(market, scope),
      JSON.stringify(
        [id, ...prior.filter((item) => item !== id)].slice(0, recentLimit),
      ),
    );
  } catch {
    // Recent views are optional when tab storage is unavailable.
  }
}
