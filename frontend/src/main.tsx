import { createRoot } from "react-dom/client";
import { lazy, Suspense, useState, useEffect } from "react";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
  useMutation,
} from "@tanstack/react-query";
import {
  LayoutDashboard,
  FolderGit2,
  Search,
  Bot,
  Network,
  ChartColumn,
  SquareTerminal,
  ChevronRight,
  PanelLeft,
  KeyRound,
  LogOut,
  RefreshCw,
  Plus,
  Layers3,
  ArrowRight,
  BookOpen,
} from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
import { active, client, type Workspace } from "./api";
import { Badge, Busy, Empty, ErrorBox, Heading, Modal } from "./ui";
import { Overview, Benchmarks, Docs } from "./Reports";
import { Add, Repositories } from "./Repositories";
const Graph = lazy(() => import("./Graph").then((m) => ({ default: m.Graph })));
const SearchPage = lazy(() =>
  import("./Code").then((m) => ({ default: m.SearchPage })),
);
const Assistant = lazy(() =>
  import("./Code").then((m) => ({ default: m.Assistant })),
);
const pages = [
  ["overview", "Overview", LayoutDashboard],
  ["repositories", "Repositories", FolderGit2],
  ["search", "Code Search", Search],
  ["assistant", "AI Assistant", Bot],
  ["graph", "Knowledge Graph", Network],
  ["benchmarks", "Benchmarks", ChartColumn],
  ["api", "MCP & API", SquareTerminal],
] as const;
const cache = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});
function Login({
  close,
  onConnect,
}: {
  close: () => void;
  onConnect: (token: string) => void;
}) {
  const [token, set] = useState("");
  const login = useMutation({
    mutationFn: () => client(token.trim()).json<Workspace>("/v1/workspace"),
    onSuccess: (data) => {
      cache.setQueryData(["workspace"], data);
      onConnect(token.trim());
      close();
    },
  });
  return (
    <Modal title="Connect workspace" close={close}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          login.mutate();
        }}
      >
        <label>
          CodeAtlas API key
          <input
            type="password"
            autoFocus
            required
            maxLength={256}
            disabled={login.isPending}
            value={token}
            autoComplete="off"
            placeholder="Enter your API key"
            onChange={(e) => set(e.target.value)}
          />
        </label>
        <p>
          Your key stays in memory until you reload or disconnect. Use a
          dashboard operator key to add repositories.
        </p>
        <ErrorBox error={login.error} />
        <button disabled={!token.trim() || login.isPending} className="primary">
          {login.isPending ? "Connecting…" : "Connect"}
        </button>
      </form>
    </Modal>
  );
}
function App() {
  const [hash, setHash] = useState(location.hash),
    [token, auth] = useState(""),
    [selected, choose] = useState(""),
    [dialog, popup] = useState(""),
    [menu, toggle] = useState(false);
  const [page, title] = pages.find((p) => "#" + p[0] === hash) || pages[0];
  useEffect(() => {
    const nav = () => {
      setHash(location.hash);
      toggle(false);
      window.scrollTo(0, 0);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") toggle(false);
      if (
        (e.metaKey || e.ctrlKey) &&
        e.key === "k" &&
        !document.querySelector("dialog")
      ) {
        e.preventDefault();
        location.hash = "search";
      }
    };
    window.addEventListener("hashchange", nav);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("hashchange", nav);
      window.removeEventListener("keydown", key);
    };
  }, []);
  useEffect(() => {
    document.title = title + " · CodeAtlas";
  }, [title]);
  const api = client(token);
  const ws = useQuery({
    queryKey: ["workspace"],
    enabled: !!token,
    queryFn: ({ signal }) =>
      api.json<Workspace>("/v1/workspace", undefined, signal),
    refetchInterval: (q) =>
      q.state.data?.repositories.some((r) => r.activity.some(active))
        ? 3000
        : 30000,
  });
  const system = useQuery({
    queryKey: ["health"],
    queryFn: async ({ signal }) => {
      const alive = await api.json<{ status: string }>(
        "/health",
        undefined,
        signal,
      );
      if (alive.status !== "alive") throw Error("Offline");
      return (await fetch("/ready", { signal })).ok;
    },
    refetchInterval: 30000,
  });
  const data = token ? ws.data : undefined,
    repos = data?.repositories,
    indexed = repos?.filter((r) => r.commit) || [],
    repo = indexed.find((r) => r.alias === selected) || indexed[0];
  const close = () => popup(""),
    connect = () => popup("login"),
    add = () => popup("add");
  const subs: Record<string, string> = {
    search: "Find code by meaning, identifiers or relationships.",
    assistant: "Ask a question grounded in the published source.",
    graph: "Explore file dependencies, symbols and change impact.",
  };
  const status = system.isPending
    ? "Checking system"
    : system.error
      ? "API offline"
      : system.data
        ? "System online"
        : "API online · not ready";
  const nav = pages.map(([id, name, Icon]) => (
    <a
      key={id}
      href={"#" + id}
      onClick={() => toggle(false)}
      aria-current={id === page ? "page" : undefined}
    >
      <Icon />
      {name}
    </a>
  ));
  return (
    <div className={menu ? "app toggle" : "app"}>
      {menu && (
        <button
          className="shade"
          aria-label="Close menu"
          onClick={() => toggle(false)}
        />
      )}
      <aside>
        <a className="brand" href="#overview">
          <img src="/mark.svg" width="34" alt="" />
          CodeAtlas
        </a>
        <nav>
          <small>Workspace</small>
          {nav.slice(0, 5)}
          <small>Resources</small>
          {nav.slice(5)}
        </nav>
        <div className="foot">
          <a href="/docs" target="_blank" rel="noreferrer">
            <BookOpen />
            API documentation
          </a>
          <div className="row">
            <span className="tile">
              <Layers3 />
            </span>
            <div>
              <b>Local workspace</b>
              <p className="small">{data ? "Connected" : "Not connected"}</p>
            </div>
          </div>
        </div>
      </aside>
      <main>
        <div className="top">
          <div className="row">
            <button
              className="icon"
              aria-label="Toggle sidebar"
              onClick={() => toggle(!menu)}
            >
              <PanelLeft />
            </button>
            <span className="crumb">Workspace</span>
            <ChevronRight className="crumb" />
            <b>{title}</b>
          </div>
          <div className="row">
            <button
              className="quick"
              onClick={() => (location.hash = "search")}
            >
              <Search />
              Search code<kbd>Ctrl K</kbd>
            </button>
            <Badge ok={!!system.data && !system.error} label={status} />
            <button
              aria-label="Refresh system and workspace"
              className="icon"
              onClick={() => {
                void system.refetch();
                if (token) void ws.refetch();
              }}
            >
              <RefreshCw
                className={
                  system.isFetching || ws.isFetching ? "animate-spin" : ""
                }
              />
            </button>
            {token ? (
              <button
                className="icon"
                aria-label="Disconnect"
                title="Disconnect"
                onClick={() => {
                  auth("");
                  choose("");
                  cache.clear();
                  location.hash = "overview";
                }}
              >
                <LogOut />
              </button>
            ) : (
              <button
                className="icon"
                title="Connect"
                aria-label="Connect"
                onClick={connect}
              >
                <KeyRound />
              </button>
            )}
          </div>
        </div>
        <div className="content">
          <ErrorBox error={ws.error} />
          {page === "overview" ? (
            <Overview
              repos={repos}
              connect={connect}
              add={data?.admin ? add : undefined}
            />
          ) : page === "benchmarks" ? (
            <Benchmarks />
          ) : page === "api" ? (
            <Docs />
          ) : !data ? (
            <>
              <Heading
                title={title}
                sub={subs[page] || "Manage repository snapshots."}
              />
              <Empty>
                Connect your workspace to continue.
                <button className="primary" onClick={connect}>
                  <KeyRound />
                  Connect workspace
                </button>
              </Empty>
            </>
          ) : page === "repositories" ? (
            <Repositories
              api={api}
              workspace={data}
              choose={choose}
              add={add}
            />
          ) : (
            <>
              <Heading title={title} sub={subs[page]}>
                {repo && (
                  <label className="row">
                    <FolderGit2 />
                    <select
                      aria-label="Indexed repository"
                      value={repo.alias}
                      onChange={(e) => choose(e.target.value)}
                    >
                      {indexed.map((r) => (
                        <option value={r.alias} key={r.alias}>
                          {r.name} · {r.commit?.slice(0, 8)}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </Heading>
              {!repo ? (
                <Empty>
                  No indexed repositories yet.
                  <a className="link row" href="#repositories">
                    {data.admin ? <Plus /> : <ArrowRight />}Manage repositories
                  </a>
                </Empty>
              ) : (
                <Suspense fallback={<Busy />} key={repo.alias + repo.commit}>
                  {page === "graph" ? (
                    <Graph api={api} repo={repo} />
                  ) : page === "search" ? (
                    <SearchPage api={api} repo={repo} />
                  ) : (
                    <Assistant
                      api={api}
                      repo={repo}
                      generation={data.generation}
                    />
                  )}
                </Suspense>
              )}
            </>
          )}
        </div>
      </main>
      {dialog === "login" && <Login close={close} onConnect={auth} />}
      {dialog === "add" && data?.admin && (
        <Add api={api} close={close} choose={choose} />
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={cache}>
    <App />
  </QueryClientProvider>,
);
