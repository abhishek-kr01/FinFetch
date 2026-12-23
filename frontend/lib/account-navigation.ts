import { readScreen, screenerHref } from "@/lib/screener";
import { comparisonHref, readComparison } from "@/lib/comparison";

const destinations = new Set([
  "/",
  "/explore",
  "/explore/screener",
  "/compare",
  "/settings",
  "/watchlists",
  "/watchlists?view=alerts",
  "/notifications",
  "/library",
  "/ai",
  "/admin",
]);

export const accountSteps = [
  "sign-in",
  "create",
  "verify",
  "forgot",
  "reset",
  "google",
  "welcome",
  "deleted",
] as const;
export type AccountStep = (typeof accountSteps)[number];

export function accountDestination(value: string | null): string {
  if (value?.startsWith("/compare?") && value.length < 1600) {
    const params = new URLSearchParams(value.slice("/compare?".length));
    const parsed = readComparison(
      params.get("market"),
      params.get("listings"),
      params.get("performance"),
      params.get("metrics"),
    );
    return comparisonHref(
      parsed.market,
      parsed.selected,
      parsed.performance,
      parsed.metrics,
    );
  }
  if (value?.startsWith("/explore/screener?") && value.length < 1600) {
    const params = new URLSearchParams(
      value.slice("/explore/screener?".length),
    );
    return screenerHref(readScreen(params.get("market"), params.get("screen")));
  }
  return value && destinations.has(value) ? value : "/";
}

export function signInFor(destination: string): string {
  return `/account/sign-in?next=${encodeURIComponent(accountDestination(destination))}`;
}
