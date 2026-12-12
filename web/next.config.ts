import type { NextConfig } from "next";

const config: NextConfig = {
  output: "standalone",
  devIndicators: false,
  // The README sends people to 127.0.0.1; without this the dev server blocks its own scripts there.
  allowedDevOrigins: ["127.0.0.1"],
};

export default config;
