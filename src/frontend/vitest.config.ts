import path from "node:path";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "src"),
      // server-only throws outside the React server runtime; tests import server modules directly.
      "server-only": path.resolve(__dirname, "src/test/empty.ts"),
    },
  },
  test: {
    // Server code runs in "node"; component tests opt into a browser DOM with a `// @vitest-environment jsdom`
    // comment at the top of the file.
    environment: "node",
    include: ["src/**/*.test.{ts,tsx}"],
    // `npm run test:coverage` (used by CI): coverage of the app code, tests and test helpers excluded. CI fails
    // below 70 % lines, the same rule as the Python components.
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/**/*.test.{ts,tsx}", "src/test/**"],
      reporter: ["text", "html", "json-summary", "json"],
      reportsDirectory: "coverage",
      thresholds: { lines: 70 },
    },
  },
});
