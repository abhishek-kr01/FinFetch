const backendOrigin = (() => {
  try {
    const value =
      process.env.FINFETCH_BACKEND_ORIGIN ?? "http://127.0.0.1:8000";
    const url = new URL(value);
    if (
      (url.protocol === "https:" || url.protocol === "http:") &&
      !url.username &&
      !url.password &&
      !url.search &&
      !url.hash &&
      url.pathname === "/" &&
      (url.protocol === "https:" ||
        ["127.0.0.1", "localhost", "[::1]"].includes(url.hostname))
    ) {
      return url.origin;
    }
  } catch {
    // Print only the setting name, never the supplied value.
  }
  throw new Error(
    "FINFETCH_BACKEND_ORIGIN must be a loopback HTTP or HTTPS origin.",
  );
})();

/** @type {import("next").NextConfig} */
const config = {
  poweredByHeader: false,
  async headers() {
    const headers = [
      { key: "Cache-Control", value: "private, no-store" },
      { key: "Referrer-Policy", value: "no-referrer" },
    ];
    return [
      { source: "/account/:path*", headers },
      { source: "/settings", headers },
      { source: "/notifications", headers },
      { source: "/ai", headers },
      { source: "/library", headers },
      { source: "/admin/:path*", headers },
      {
        source: "/:path*",
        headers: [
          {
            key: "Content-Security-Policy",
            value: "frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
          },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "X-Content-Type-Options", value: "nosniff" },
        ],
      },
    ];
  },
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: `${backendOrigin}/api/v1/:path*`,
      },
    ];
  },
};

export default config;
