import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { AppShell } from "@/components/app-shell";

test("the signed-in shell accepts an account from its caller and preserves navigation order", () => {
  const html = renderToStaticMarkup(
    createElement(AppShell, {
      title: "Home",
      current: "home",
      account: { name: "Researcher" },
    }),
  );
  const nav = html.match(/<nav\b[^>]*>(.*?)<\/nav>/)?.[1] ?? "";
  const labels = [
    "Home",
    "Explore",
    "Watchlists",
    "News",
    "Library",
    "FinFetch AI",
  ];
  expect(
    nav.match(/\b(?:Home|Explore|Watchlists|News|Library|FinFetch AI)\b/g),
  ).toEqual(labels);
  expect(
    Array.from(nav.matchAll(/<a\b[^>]*href="([^"]+)"/g), (link) => link[1]),
  ).toEqual(["/", "/explore", "/watchlists", "/news", "/library", "/ai"]);
  expect(html).toContain("Researcher · Account");
  expect(html).not.toContain("Sign in");
});
