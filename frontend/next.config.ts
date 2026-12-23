import type { NextConfig } from "next";

/**
 * The backend, as the Next server reaches it. The browser never calls it
 * directly: `/api/v1/*` on this origin is proxied there, which is what makes
 * the API's HttpOnly, SameSite=Strict session cookie first-party. The API's
 * CORS_ORIGINS must list this site's origin, because the API checks the
 * Origin of every cookie-authenticated write against it.
 */
const BACKEND_URL = (
  process.env.BACKEND_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://localhost:8000"
).replace(/\/$/, "");

const nextConfig: NextConfig = {
  cacheComponents: true,
  // The API's own hardening headers, for the pages. The Content-Security-
  // Policy is not here: it carries a per-request nonce, so `proxy.ts` sets it
  // (policy in `lib/csp.ts`).
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
          { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
        ],
      },
    ];
  },
  // Pages the 2026-12 redesign removed; old links land on the bots list.
  async redirects() {
    const gone = ["analytics", "compare", "projects", "reports", "runs", "scenarios", "suites", "new-test", "providers", "workspace"];
    return [
      ...gone.map((name) => ({ source: `/app/${name}/:path*`, destination: "/app", permanent: false })),
      { source: "/app/bots", destination: "/app", permanent: false },
      { source: "/app/settings/:path+", destination: "/app/settings", permanent: false },
    ];
  },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${BACKEND_URL}/api/v1/:path*` }];
  },
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
