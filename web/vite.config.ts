import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import { realServices } from "./dev/realServices.ts";
import { siteConfig } from "./dev/siteConfig.ts";

export default defineConfig({
  plugins: [react(), realServices(), siteConfig(process.env.VITE_WEB_CONFIG)],
  server: { host: "127.0.0.1", port: Number(process.env.PORT ?? 5173), strictPort: true },
  test: { include: ["src/**/*.test.ts", "dev/**/*.test.ts"] },
});
