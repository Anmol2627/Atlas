import { defineConfig } from "vite";
import tailwindcss from "@tailwindcss/vite";
import { readFileSync } from "node:fs";
// Only include experiment summaries. Raw queries and repository data stay outside the bundle.
const load = (name) =>
  JSON.parse(
    readFileSync(
      new URL("../../benchmarks/results/" + name + ".json", import.meta.url),
      "utf8",
    ),
  );
const adaptive = load("adaptive");
const report = {
  commit: adaptive.commit,
  device: adaptive.device,
  release: load("v1/summary"),
  modes: adaptive.summary.all,
  indexing: load("incremental"),
  retrieval: load("retrieval-test-hnsw").summary,
  graph: load("graph").metrics.all,
};
export default defineConfig({
  plugins: [tailwindcss()],
  define: { __REPORT__: JSON.stringify(report) },
  server: {
    host: "127.0.0.1",
    proxy: {
      "^/(v1/|ready|health|docs|openapi.json|redoc)": "http://127.0.0.1:8000",
    },
  },
});
