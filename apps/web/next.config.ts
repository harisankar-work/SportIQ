import type { NextConfig } from "next";

// Optional: serve the analysis API from this app's own address, at /sportiq-api/*. Used in GitHub
// Codespaces (.devcontainer/), where each forwarded port is a separate signed-in address and the
// browser cannot call port 8000 directly. Set both before `npm run build`:
//   SPORTIQ_API_PROXY_TARGET=http://127.0.0.1:8000  NEXT_PUBLIC_SPORTIQ_API_URL=/sportiq-api
const apiProxyTarget = process.env.SPORTIQ_API_PROXY_TARGET?.replace(/\/$/, "");

const nextConfig: NextConfig = {
  /* config options here */
  async rewrites() {
    return apiProxyTarget ? [{ source: "/sportiq-api/:path*", destination: `${apiProxyTarget}/:path*` }] : [];
  },
  // The pass-through buffers request bodies, 10 MB by default, which would cut video uploads short:
  // allow the API's own upload limit (SPORTIQ_MAX_UPLOAD_MB, 500 by default).
  ...(apiProxyTarget ? { experimental: { proxyClientMaxBodySize: "500mb" } } : {}),
  cacheComponents: true,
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
