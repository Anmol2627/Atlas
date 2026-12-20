import { useState } from "react";
import {
  BarChart3,
  ArrowRight,
  Boxes,
  Files,
  Braces,
  Layers3,
  Timer,
  Target,
  Network,
  ChartNoAxesColumn,
  ExternalLink,
  BookOpen,
  Terminal,
  KeyRound,
  GitCommitHorizontal,
} from "lucide-react";
import { Heading, Empty } from "./ui";
import type { Repo } from "./api";
import { Layers } from "./Layers";
declare const __REPORT__: {
  commit: string;
  device: string;
  release: Record<
    string,
    {
      r5: number;
      r10: number;
      mrr: number;
      ndcg: number;
      top1: number;
      median: number;
      p95: number;
      tokens: number;
    }
  >;
  modes: Record<
    string,
    { recall5: number; mrr5: number; ndcg5: number; median_ms: number }
  >;
  indexing: {
    changed_pct: number;
    full_s: number;
    incremental_s: number;
    speedup: number;
  }[];
  retrieval: Record<
    string,
    { recall10: number; mrr10: number; p95_ms: number }
  >;
  graph: { precision: number; recall: number };
};
const report = __REPORT__;
const percent = (n: number) => (n * 100).toFixed(1) + "%";
const names: Record<string, string> = {
  fixed: "Fixed windows",
  ast: "AST dense",
  rerank: "Hybrid + reranker",
  naive: "Naive RAG",
  hybrid: "Hybrid",
  reranked: "Reranked",
  graph: "Graph-enhanced",
  adaptive: "Adaptive",
  bm25: "BM25",
  dense: "Dense · HNSW",
  exact: "Dense · exact neighbors",
};
const label = (k: string) => names[k] ?? k;
function Chart() {
  const [metric, set] = useState<"recall5" | "mrr5" | "ndcg5">("recall5");
  return (
    <section className="panel">
      <div className="between gap-2">
        <h2>Retrieval comparison</h2>
        <select
          aria-label="Chart metric"
          className="compact"
          value={metric}
          onChange={(e) => set(e.target.value as typeof metric)}
        >
          <option value="recall5">Recall@5</option>
          <option value="mrr5">MRR@5</option>
          <option value="ndcg5">nDCG@5</option>
        </select>
      </div>
      <p className="small mb-6">Development queries · adaptive.json</p>
      {Object.entries(report.modes).map(([k, v]) => (
        <div key={k} className="bar">
          <span>{label(k)}</span>
          <div>
            <i
              className={k === "naive" ? "baseline" : ""}
              style={{ width: percent(v[metric]) }}
            />
          </div>
          <b>
            {metric === "recall5" ? percent(v[metric]) : v[metric].toFixed(3)}
          </b>
        </div>
      ))}
    </section>
  );
}
function Stats({ repos }: { repos?: Repo[] }) {
  const { graph, naive } = report.modes;
  const total = (key: "symbols" | "files" | "chunks") =>
    repos!.reduce((s, r) => s + r[key], 0).toLocaleString();
  const stats: [typeof Boxes, string, string][] = repos
    ? [
        [Boxes, "Repositories", String(repos.length)],
        [Files, "Indexed files", total("files")],
        [Braces, "Code symbols", total("symbols")],
        [Layers3, "Indexed chunks", total("chunks")],
      ]
    : [
        [Target, "Baseline Recall@5", percent(naive.recall5)],
        [Network, "Graph Recall@5", percent(graph.recall5)],
        [ChartNoAxesColumn, "Graph MRR@5", graph.mrr5.toFixed(3)],
        [Timer, "Graph median", graph.median_ms.toFixed(1) + " ms"],
      ];
  return (
    <div className="stats">
      {stats.map(([Icon, title, value], i) => (
        <div className={"panel stat tone" + i} key={title}>
          <div className="row">
            <span className="tile">
              <Icon />
            </span>
            {title}
          </div>
          <strong>{value}</strong>
        </div>
      ))}
    </div>
  );
}
export function Overview({
  repos,
  connect,
  add,
}: {
  repos?: Repo[];
  connect: () => void;
  add?: () => void;
}) {
  const activity = repos
    ?.flatMap((r) => [
      ...r.activity.map((a) => ({ ...a, name: r.name })),
      ...r.history.map((h) => ({
        name: r.name,
        time: h.time,
        status: "Published",
        stage: h.commit.slice(0, 8),
      })),
    ])
    .sort((a, b) => b.time.localeCompare(a.time))
    .slice(0, 5);
  return (
    <>
      <Heading
        title="Overview"
        sub={
          repos
            ? "Repository coverage and recent indexing activity."
            : "Your repository intelligence workspace."
        }
      >
        {add && (
          <button className="primary" onClick={add}>
            + Add repository
          </button>
        )}
      </Heading>
      {!repos && (
        <section className="hero">
          <Layers />
          <div>
            <h2>Connect your workspace</h2>
            <p>
              Use your Atlas API key to explore repositories, search code and
              trace dependencies.
            </p>
            <button className="primary" onClick={connect}>
              <KeyRound />
              Connect workspace
            </button>
          </div>
        </section>
      )}
      {!repos && (
        <div className="between">
          <h2>Benchmark snapshot</h2>
          <a className="row link" href="#benchmarks">
            All benchmarks <ArrowRight />
          </a>
        </div>
      )}
      <Stats repos={repos} />
      <div className="split">
        <Chart />
        {repos ? (
          <section className="panel">
            <div className="between">
              <h2>Recent activity</h2>
              <a href="#repositories" aria-label="View repositories">
                <ArrowRight />
              </a>
            </div>
            {!activity?.length ? (
              <Empty>No indexing activity yet.</Empty>
            ) : (
              activity.map((a, i) => (
                <div key={i} className="listrow">
                  <GitCommitHorizontal />
                  <div className="min-w-0">
                    <b className="block truncate">{a.name}</b>
                    <p className="small">
                      {a.status} · {a.stage}
                    </p>
                  </div>
                  <time>{new Date(a.time).toLocaleString()}</time>
                </div>
              ))
            )}
          </section>
        ) : (
          <section className="panel">
            <h2>Indexing speedup</h2>
            <p className="small mb-4">
              Full vs. incremental · incremental.json
            </p>
            {report.indexing.map((r) => (
              <div key={r.changed_pct} className="listrow">
                <span className="tile">
                  <Layers3 />
                </span>
                <div>
                  {r.changed_pct}% changed
                  <p className="small">
                    {r.full_s.toFixed(2)}s → {r.incremental_s.toFixed(2)}s
                  </p>
                </div>
                <b className="ml-auto">{r.speedup.toFixed(2)}×</b>
              </div>
            ))}
          </section>
        )}
      </div>
      <p className="row small">
        <BarChart3 />
        Recorded experiments · {report.device} ·{" "}
        <a className="link" href="#benchmarks">
          View methodology &amp; targets
        </a>
      </p>
    </>
  );
}
export function Benchmarks() {
  return (
    <>
      <Heading
        title="Benchmarks"
        sub={
          "Recorded experiments · " +
          report.device +
          " · development snapshot " +
          report.commit.slice(0, 8)
        }
      />
      <section className="panel">
        <h2>Atlas v1 · File localization</h2>
        <p className="small mb-4">
          395 questions across eight Python repositories · 23 hand-written and
          372 generated. The first occurrence of each file counts. Latency
          excludes context assembly.
        </p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Pipeline</th>
                <th>Recall@5</th>
                <th>Recall@10</th>
                <th>MRR@10</th>
                <th>nDCG@10</th>
                <th>Top 1</th>
                <th>Median</th>
                <th>p95</th>
                <th>Mean tokens</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(report.release).map(([k, v]) => (
                <tr key={k}>
                  <td>{label(k)}</td>
                  <td>{percent(v.r5)}</td>
                  <td>{percent(v.r10)}</td>
                  <td>{v.mrr.toFixed(3)}</td>
                  <td>{v.ndcg.toFixed(3)}</td>
                  <td>{percent(v.top1)}</td>
                  <td>{v.median.toFixed(1)} ms</td>
                  <td>{v.p95.toFixed(1)} ms</td>
                  <td>{Math.round(v.tokens)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="small">Source · benchmarks/results/v1/summary.json</p>
      </section>
      <h2>Earlier experiments</h2>
      <Stats />
      <Chart />
      <section className="panel">
        <h2>Retrieval quality &amp; latency</h2>
        <p>
          Development ablation · adaptive.json · same queries for each pipeline
        </p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Pipeline</th>
                <th>Recall@5</th>
                <th>MRR@5</th>
                <th>nDCG@5</th>
                <th>Median</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(report.modes).map(([k, v]) => (
                <tr key={k}>
                  <td>{label(k)}</td>
                  <td>{percent(v.recall5)}</td>
                  <td>{v.mrr5.toFixed(3)}</td>
                  <td>{v.ndcg5.toFixed(3)}</td>
                  <td>{v.median_ms.toFixed(2)} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <h2>Held-out retrieval</h2>
        <p>retrieval-test-hnsw.json · separate test set, different cutoff</p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Mode</th>
                <th>Recall@10</th>
                <th>MRR@10</th>
                <th>p95</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(report.retrieval).map(([k, v]) => (
                <tr key={k}>
                  <td>{label(k)}</td>
                  <td>{percent(v.recall10)}</td>
                  <td>{v.mrr10.toFixed(3)}</td>
                  <td>{v.p95_ms.toFixed(2)} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <h2>Incremental indexing</h2>
        <p>Controlled workloads · incremental.json</p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Changed</th>
                <th>Full</th>
                <th>Incremental</th>
                <th>Speedup</th>
              </tr>
            </thead>
            <tbody>
              {report.indexing.map((r) => (
                <tr key={r.changed_pct}>
                  <td>{r.changed_pct}%</td>
                  <td>{r.full_s.toFixed(2)}s</td>
                  <td>{r.incremental_s.toFixed(2)}s</td>
                  <td>{r.speedup.toFixed(2)}×</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <h2>Project targets · unverified at scale</h2>
        <p>
          Recall@10 ≥ 90% · MRR ≥ 0.75 · retrieval p95 &lt; 500 ms · indexing
          speedup ≥ 5×
        </p>
      </section>
    </>
  );
}
const tools = {
  search_code: "Rank code using semantic and lexical evidence.",
  find_symbol: "Locate a declaration by exact name or UID.",
  get_file_context: "Read up to 100 committed lines.",
  find_references: "Find owners of static references.",
  get_call_graph: "Traverse callers or callees.",
  analyze_impact: "Follow potential dependents.",
  get_related_tests: "Find inferred test links.",
  get_repo_structure: "List files or declarations.",
};
export function Docs() {
  return (
    <>
      <Heading title="MCP & API" sub="Integrate Atlas with tools and agents." />
      <div className="split">
        <section className="panel">
          <h2 className="row">
            <Terminal />
            MCP tools
          </h2>
          {Object.entries(tools).map(([k, v]) => (
            <div className="listrow" key={k}>
              <div>
                <code>{k}</code>
                <p>{v}</p>
              </div>
            </div>
          ))}
        </section>
        <div className="stack">
          <section className="panel">
            <h2 className="row">
              <BookOpen />
              REST API
            </h2>
            <p className="my-3">
              Pass X-API-Key with each request. Keep the returned commit for
              follow-up reads.
            </p>
            <a
              className="row link"
              href="/docs"
              target="_blank"
              rel="noreferrer"
            >
              Swagger UI <ExternalLink />
            </a>
            <a
              className="row link mt-3"
              href="/openapi.json"
              target="_blank"
              rel="noreferrer"
            >
              OpenAPI schema <ExternalLink />
            </a>
          </section>
          <section className="panel">
            <h2>Agent configuration</h2>
            <p className="my-3">
              From the trusted project root, supply ATLAS_CLIENT_KEY through the
              host’s secret store. Use a read-only grant.
            </p>
            <pre>
              {JSON.stringify(
                {
                  mcpServers: {
                    atlas: {
                      command: "uv",
                      args: ["run", "python", "-m", "atlas.api.mcp"],
                    },
                  },
                },
                null,
                2,
              )}
            </pre>
            <p className="mt-3">Streamable HTTP with X-API-Key</p>
            <code>http://127.0.0.1:8000/mcp/</code>
          </section>
        </div>
      </div>
    </>
  );
}
