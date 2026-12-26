import Link from "next/link";
import { exploreHref, type Market } from "@/lib/market";

export const destinations = [
  {
    id: "home",
    label: "Home",
    href: "/",
    guest: true,
    icon: "M3 10l9-7 9 7v10H3z M9 20v-6h6v6",
  },
  {
    id: "explore",
    label: "Explore",
    href: "/explore",
    guest: true,
    icon: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z M16 8l-2 6-6 2 2-6z",
  },
  {
    id: "watchlists",
    label: "Watchlists",
    href: "/watchlists",
    guest: false,
    icon: "M6 3h12v18l-6-4-6 4z",
  },
  {
    id: "news",
    label: "News",
    href: "/news",
    guest: true,
    icon: "M4 4h16v16H4z M8 8h8 M8 12h8 M8 16h5",
  },
  {
    id: "library",
    label: "Library",
    href: "/library",
    guest: false,
    icon: "M3 6h7l2 2h9v12H3z",
  },
  {
    id: "ai",
    label: "FinFetch AI",
    href: "/ai",
    guest: false,
    icon: "M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z",
  },
] as const;

export type Destination = (typeof destinations)[number]["id"];

export function ShellNavigation({
  current,
  signedIn,
  enabled,
  market,
  onNavigate,
}: {
  current?: Destination;
  signedIn: boolean;
  enabled: readonly Destination[];
  market: Market;
  onNavigate?: () => void;
}) {
  return (
    <nav aria-label="Primary">
      <ul className="space-y-1">
        {destinations
          .filter((item) => signedIn || item.guest)
          .map((item) => {
            const active = current === item.id;
            const content = (
              <>
                <span className="flex min-w-0 items-center gap-3">
                  <svg
                    aria-hidden="true"
                    width="20"
                    height="20"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.6"
                    strokeLinejoin="round"
                    className="shrink-0"
                  >
                    <path d={item.icon} />
                  </svg>
                  {item.label}
                </span>
                {active && <span className="text-[0.8125rem]">Current</span>}
              </>
            );
            const classes =
              "nav-link flex min-h-11 items-center justify-between gap-2 rounded-lg border-s-4 border-transparent px-3 py-2 text-sm";

            return (
              <li key={item.id}>
                {enabled.includes(item.id) ? (
                  <Link
                    className={`${classes} hover:bg-[var(--neutral-hover)]`}
                    aria-current={active ? "page" : undefined}
                    href={
                      item.id === "explore" && market === "IN"
                        ? exploreHref({ market, q: "" })
                        : item.id === "home" && market === "IN"
                          ? "/?market=IN"
                          : item.href
                    }
                    onClick={onNavigate}
                  >
                    {content}
                  </Link>
                ) : (
                  <span className={`${classes} secondary-text`}>
                    {content}
                    <span className="text-[0.8125rem]">Unavailable</span>
                  </span>
                )}
              </li>
            );
          })}
      </ul>
    </nav>
  );
}
