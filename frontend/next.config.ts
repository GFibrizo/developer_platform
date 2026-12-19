import type { NextConfig } from "next";

const config: NextConfig = {
  async rewrites() {
    if (process.env.PLATFORM_MODE === "pilot") return [];
    return [
      {
        source: "/api/:path*",
        destination:
          (process.env.PLATFORM_API ?? "http://127.0.0.1:8000") + "/:path*",
      },
    ];
  },
};

export default config;
