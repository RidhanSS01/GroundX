import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The e2e run builds into its own folder so it never overwrites the normal build (or a running dev server).
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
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
