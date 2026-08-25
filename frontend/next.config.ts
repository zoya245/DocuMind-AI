import type { NextConfig } from "next";
import bundleAnalyzer from "@next/bundle-analyzer";

const withBundleAnalyzer = bundleAnalyzer({
  enabled: process.env.ANALYZE === "true",
  analyzerMode: "static",
  openAnalyzer: false,
});

const nextConfig: NextConfig = {
  // The consolidated `radix-ui` package is imported as a namespace barrel in
  // src/components/ui/* — this rewrites those to per-primitive deep imports
  // so dev compiles (and any non-tree-shaken prod graph) stay small.
  experimental: {
    optimizePackageImports: ["radix-ui", "lucide-react"],
  },
};

export default withBundleAnalyzer(nextConfig);
