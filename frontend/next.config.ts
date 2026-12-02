import type { NextConfig } from "next";

// Django serves the API, sign-in, 2FA and the pages not moved yet. Everything
// outside /app goes to Django on the same origin, so the session cookie, CSRF
// and 2FA work unchanged and no CORS is needed (D91).
const DJANGO_URL = process.env.DJANGO_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  basePath: "/app",
  reactStrictMode: true,
  poweredByHeader: false,
  // Django URLs end with a slash; Next must pass them through untouched.
  skipTrailingSlashRedirect: true,
  async redirects() {
    return [{ source: "/", destination: "/app", basePath: false, permanent: false }];
  },
  async rewrites() {
    return {
      beforeFiles: [],
      afterFiles: [],
      // The first rule keeps the trailing slash Django's URLs need.
      fallback: [
        { source: "/:path*/", destination: `${DJANGO_URL}/:path*/`, basePath: false },
        { source: "/:path*", destination: `${DJANGO_URL}/:path*`, basePath: false },
      ],
    };
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "same-origin" },
          { key: "X-Frame-Options", value: "DENY" },
        ],
      },
    ];
  },
};

export default config;
