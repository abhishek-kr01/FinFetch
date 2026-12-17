const destinations = new Set([
  "/",
  "/explore",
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
  return value && destinations.has(value) ? value : "/";
}

export function signInFor(destination: string): string {
  return `/account/sign-in?next=${encodeURIComponent(accountDestination(destination))}`;
}
