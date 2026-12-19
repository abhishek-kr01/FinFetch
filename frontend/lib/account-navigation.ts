import { readScreen, screenerHref } from "@/lib/screener";

const destinations = new Set([
  "/",
  "/explore",
  "/explore/screener",
  "/settings",
  "/watchlists",
  "/library",
  "/ai",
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
