import { useState, useRef, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { Highlight, themes } from "prism-react-renderer";
import { Search, FileCode2, ArrowUp, Square, Bot } from "lucide-react";
import { root, type Item, type Result, type Scope } from "./api";
import { ErrorBox, Empty, Busy } from "./ui";
function Code({ item }: { item: Item }) {
  const language = item.path.endsWith(".py")
    ? "python"
    : item.path.endsWith(".js")
      ? "javascript"
      : "tsx";
  return (
    <div className="viewer">
      <div className="row">
        <FileCode2 />
        {item.path} · L{item.start}–{item.end}
      </div>
      <Highlight
        theme={themes.vsDark}
        code={(item.text ?? "").replace(/\n$/, "")}
        language={language}
      >
        {({ tokens, getLineProps, getTokenProps }) => (
          <pre tabIndex={0}>
            {tokens.map((line, i) => (
              <div key={i} {...getLineProps({ line })}>
                <span className="line">{item.start + i}</span>
                {line.map((token, j) => (
                  <span key={j} {...getTokenProps({ token })} />
                ))}
              </div>
            ))}
          </pre>
        )}
      </Highlight>
    </div>
  );
}
export function Preview({ api, repo, item }: Scope & { item: Item }) {
  const end = Math.min(item.end, item.start + 99);
  const result = useQuery({
    queryKey: ["context", repo.alias, repo.commit, item.path, item.start, end],
    enabled: item.text == null,
    queryFn: ({ signal }) =>
      api.json<Result>(
        root(repo) + "/context",
        { path: item.path, start: item.start, end, commit: repo.commit },
        signal,
      ),
  });
  if (item.text != null) return <Code item={item} />;
  if (result.error) return <ErrorBox error={result.error} />;
  return result.data ? (
    <>
      <Code item={result.data.items[0]} />
      {end < item.end && <p>Showing the first 100 lines.</p>}
    </>
  ) : (
    <Busy />
  );
}
export function SearchPage({ api, repo }: Scope) {
  const [request, set] = useState<{
    query: string;
    mode: string;
    path?: string;
    language?: string;
    offset: number;
  } | null>(null);
  const search = useQuery({
    queryKey: ["search", repo.alias, repo.commit, request],
    enabled: !!request,
    staleTime: 0,
    queryFn: async ({ signal }) => {
      const start = performance.now();
      const result = await api.json<Result>(
        root(repo) + "/search",
        { ...request, commit: repo.commit },
        signal,
      );
      return { ...result, elapsed: Math.round(performance.now() - start) };
    },
  });
  const data = search.data;
  return (
    <>
      <form
        className="panel stack"
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          const next = {
            query: String(form.get("query")).trim(),
            mode: String(form.get("mode")),
            language: String(form.get("language")) || undefined,
            path: String(form.get("path")).trim() || undefined,
            offset: 0,
          };
          if (JSON.stringify(next) === JSON.stringify(request))
            void search.refetch();
          else set(next);
        }}
      >
        <div className="row">
          <input
            required
            name="query"
            maxLength={1024}
            aria-label="Search query"
            placeholder="How are embeddings cached?"
          />
          <button className="primary" disabled={search.isFetching}>
            <Search />
            Search
          </button>
        </div>
        <div className="filters">
          <label>
            Retrieval mode
            <select name="mode">
              <option value="hybrid">Hybrid</option>
              <option value="exact">Exact identifier</option>
              <option value="dense">Dense</option>
              <option value="sparse">Sparse · BM25</option>
              <option value="graph">Graph-enhanced</option>
            </select>
          </label>
          <label>
            Language
            <select name="language">
              <option value="">All languages</option>
              <option value="python">Python</option>
              <option value="javascript">JavaScript</option>
              <option value="typescript">TypeScript</option>
              <option value="tsx">TSX</option>
            </select>
          </label>
          <label>
            Exact file path
            <input name="path" placeholder="src/main.py" />
          </label>
        </div>
      </form>
      {!request ? (
        <Empty>
          Enter a question or choose Exact identifier to find a declaration.
        </Empty>
      ) : search.isFetching ? (
        <Busy label="Searching this commit…" />
      ) : (
        <ErrorBox error={search.error} />
      )}
      {data && request && (
        <>
          <div className="between">
            <b>
              {data.items.length} results on this page · {request.mode}
            </b>
            <p>{data.elapsed} ms round trip</p>
          </div>
          {!data.items.length && (
            <Empty>No matches. Try removing a filter.</Empty>
          )}
          {data.items.map((item, i) => (
            <section key={i} className="panel stack">
              <div className="between">
                <b>{item.symbol || item.path.split("/").pop()}</b>
                <code>Score {item.score?.toFixed(5)}</code>
              </div>
              <Code item={item} />
            </section>
          ))}
          <div className="between">
            <button
              disabled={!request.offset}
              onClick={() => set({ ...request, offset: request.offset - 5 })}
            >
              Previous
            </button>
            <button
              disabled={data.next_offset === null}
              onClick={() => set({ ...request, offset: data.next_offset! })}
            >
              Next
            </button>
          </div>
        </>
      )}
    </>
  );
}
export function Assistant({
  api,
  repo,
  generation,
}: Scope & { generation: boolean }) {
  const [question, set] = useState(""),
    [generate, enable] = useState(false),
    [sent, send] = useState(""),
    [claims, append] = useState<string[]>([]),
    [result, publish] = useState<Result>(),
    [picked, pick] = useState<Item>(),
    [busy, wait] = useState(false),
    [error, fail] = useState<unknown>();
  const control = useRef<AbortController | null>(null);
  useEffect(() => () => control.current?.abort(), []);
  async function ask() {
    const c = new AbortController();
    control.current = c;
    wait(true);
    send(question);
    append([]);
    publish(undefined);
    fail(null);
    pick(undefined);
    try {
      await api.stream(repo, question, generate, c.signal, (event) => {
        if (event.result) publish(event.result);
        if (event.claim) append((old) => [...old, event.claim!]);
      });
    } catch (err) {
      fail(
        c.signal.aborted
          ? Error("Stopped. The response may be incomplete.")
          : err,
      );
    } finally {
      wait(false);
    }
  }
  const cites = result?.evidence?.citations || [];
  return (
    <>
      <form
        className="panel stack"
        onSubmit={(e) => {
          e.preventDefault();
          void ask();
        }}
      >
        <textarea
          aria-label="Repository question"
          maxLength={1024}
          rows={3}
          value={question}
          onChange={(e) => set(e.target.value)}
          placeholder="Which functions call this symbol?"
          disabled={busy}
        />
        <div className="between flex-wrap gap-3">
          {generation ? (
            <label className="row">
              <input
                type="checkbox"
                checked={generate}
                disabled={busy}
                onChange={(e) => enable(e.target.checked)}
              />{" "}
              Send evidence to configured LLM
            </label>
          ) : (
            <p>Retrieval only · generation is disabled on this server.</p>
          )}
          {busy ? (
            <button type="button" onClick={() => control.current?.abort()}>
              <Square />
              Stop
            </button>
          ) : (
            <button className="primary" disabled={!question.trim()}>
              <ArrowUp />
              Ask question
            </button>
          )}
        </div>
      </form>
      <ErrorBox error={error} />
      {sent && (
        <section className="panel stack" aria-live="polite">
          <h2 className="row">
            <Bot />
            {sent}
          </h2>
          {result && !result.sufficient && (
            <p>
              Insufficient evidence for a supported answer. Try naming a file or
              symbol.
            </p>
          )}
          {claims.map((c, i) => {
            const n = cites.findIndex((s) =>
              c.endsWith(
                "[" +
                  s.repository +
                  "@" +
                  s.commit +
                  " " +
                  s.path +
                  ":" +
                  s.start +
                  "-" +
                  s.end +
                  "]",
              ),
            );
            return (
              <div key={i}>
                {n < 0 ? (
                  c
                ) : (
                  <>
                    {c.slice(0, c.lastIndexOf("["))}
                    <button className="link" onClick={() => pick(cites[n])}>
                      [{n + 1}]
                    </button>
                  </>
                )}
              </div>
            );
          })}
          {busy && (
            <Busy
              label={result ? "Validating claims…" : "Retrieving evidence…"}
            />
          )}
          {result?.evidence && (
            <>
              <h3>Retrieved sources · {result.evidence.tokens} tokens</h3>
              <div className="row flex-wrap">
                {cites.map((s, i) => (
                  <button key={i} onClick={() => pick(s)}>
                    [{i + 1}] {s.path}:{s.start}–{s.end}
                  </button>
                ))}
              </div>
              {picked && <Preview api={api} repo={repo} item={picked} />}
              <details>
                <summary>Inspect retrieved context</summary>
                <pre>{result.evidence.text}</pre>
              </details>
            </>
          )}
        </section>
      )}
    </>
  );
}
