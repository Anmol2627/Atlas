import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  FolderGit2,
  Plus,
  RefreshCw,
  Trash2,
  GitBranch,
  Search,
  LoaderCircle,
} from "lucide-react";
import { active, root, type Api, type Workspace, type Scope } from "./api";
import { Badge, Empty, ErrorBox, Heading, Modal } from "./ui";
type Choose = (alias: string) => void;
export function Add({
  api,
  close,
  choose,
}: {
  api: Api;
  close: () => void;
  choose: Choose;
}) {
  const [url, set] = useState("");
  const qc = useQueryClient();
  const add = useMutation({
    mutationFn: async () => {
      const { repository } = await api.json<{ repository: string }>(
        "/v1/repositories",
        { url: url.trim() },
      );
      return repository;
    },
    onSuccess: async (alias) => {
      await qc.invalidateQueries({ queryKey: ["workspace"] });
      choose(alias);
      location.hash = "repositories";
      close();
    },
  });
  return (
    <Modal title="Add repository" close={close}>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate();
        }}
      >
        <label>
          Public GitHub URL
          <input
            required
            value={url}
            type="url"
            placeholder="https://github.com/owner/project"
            onChange={(e) => set(e.target.value)}
          />
        </label>
        <p>
          Register a public repository, then select a branch and start indexing.
          Archives must fit the 32 MiB limit.
        </p>
        <ErrorBox error={add.error} />
        <button className="primary" disabled={add.isPending}>
          {add.isPending ? "Checking GitHub…" : "Add repository"}
        </button>
      </form>
    </Modal>
  );
}
function Card({ api, repo: r, choose }: { choose: Choose } & Scope) {
  const [confirm, setConfirm] = useState(false),
    [typed, setTyped] = useState(""),
    [ref, setRef] = useState(""),
    [show, setShow] = useState(false);
  const qc = useQueryClient();
  const branches = useQuery({
    queryKey: ["branches", r.alias],
    enabled: show,
    queryFn: ({ signal }) =>
      api.json<string[]>(root(r) + "/branches", undefined, signal),
  });
  const op = useMutation({
    mutationFn: async (remove: boolean) => {
      if (remove) return api.json(root(r), undefined, undefined, r.alias);
      const payload = ref.startsWith("c:")
        ? { commit: ref.slice(2) }
        : ref
          ? { branch: ref.slice(2) }
          : {};
      return api.json(root(r) + "/sync", payload);
    },
    onSuccess: async () => {
      setConfirm(false);
      await qc.invalidateQueries({ queryKey: ["workspace"] });
    },
  });
  const last = r.activity[0],
    running = active(last);
  return (
    <section className="panel stack">
      <div className="between flex-wrap gap-3">
        <div className="row">
          <span className="tile">
            <FolderGit2 />
          </span>
          <div>
            <h2 className="break-all">{r.name}</h2>
            <p className="small">
              {r.remote ? "GitHub" : "Local"} · {r.role}
            </p>
          </div>
        </div>
        <Badge ok={!!r.commit} label={r.commit ? "Indexed" : "Unindexed"} />
      </div>
      {r.commit && (
        <div className="row flex-wrap muted">
          <GitBranch />
          {r.branch || "Detached"}{" "}
          <code title={r.commit}>{r.commit.slice(0, 9)}</code> · {r.files} files
          · {r.symbols} symbols · {r.chunks} chunks
        </div>
      )}
      {last && (
        <div className="row muted" role="status">
          {running && <LoaderCircle className="animate-spin" />}Last job ·{" "}
          {last.status} · {last.stage} · {new Date(last.time).toLocaleString()}
          {last.status === "queued" ? " · Waiting for RQ worker" : ""}
        </div>
      )}
      <div className="row flex-wrap">
        {r.role !== "read" && (
          <>
            {r.remote && !show ? (
              <button onClick={() => setShow(true)}>
                <GitBranch />
                Load branches
              </button>
            ) : null}
            <select
              aria-label={"Revision for " + r.name}
              value={ref}
              onChange={(e) => setRef(e.target.value)}
            >
              <option value="">
                {r.remote ? "Default branch" : "Local HEAD"}
              </option>
              {branches.data?.map((b) => (
                <option value={"b:" + b} key={b}>
                  {b}
                </option>
              ))}
              {r.history.map((h) => (
                <option key={h.commit} value={"c:" + h.commit}>
                  Indexed · {h.commit.slice(0, 9)} {h.branch}
                </option>
              ))}
            </select>
            <button
              className="primary"
              disabled={running || op.isPending}
              onClick={() => op.mutate(false)}
            >
              <RefreshCw />
              {running || op.isPending
                ? "Working…"
                : r.commit
                  ? "Update index"
                  : "Start indexing"}
            </button>
          </>
        )}
        {r.commit && (
          <button
            onClick={() => {
              choose(r.alias);
              location.hash = "search";
            }}
          >
            <Search />
            Search
          </button>
        )}
        {r.role === "admin" && (
          <button
            className="icon danger ml-auto"
            disabled={running || op.isPending}
            aria-label={"Delete " + r.name}
            onClick={() => {
              setTyped("");
              setConfirm(true);
            }}
          >
            <Trash2 />
          </button>
        )}
      </div>
      {branches.isFetching && <p>Loading branches…</p>}
      <ErrorBox error={branches.error || op.error} />
      {confirm && (
        <Modal title="Delete repository index?" close={() => setConfirm(false)}>
          <div className="stack">
            <p>
              Removes all indexed data and history for this repository. Source
              files stay untouched. Dashboard registrations will be removed.
            </p>
            <label>
              Type {r.name} to confirm
              <input value={typed} onChange={(e) => setTyped(e.target.value)} />
            </label>
            <ErrorBox error={op.error} />
            <button
              className="delete"
              disabled={op.isPending || typed !== r.name}
              onClick={() => op.mutate(true)}
            >
              Delete index permanently
            </button>
          </div>
        </Modal>
      )}
    </section>
  );
}
export function Repositories({
  api,
  workspace,
  add,
  choose,
}: {
  api: Api;
  workspace: Workspace;
  add: () => void;
  choose: Choose;
}) {
  return (
    <>
      <Heading
        title="Repositories"
        sub="Publish one commit per repository. Updates replace the active snapshot when ready."
      >
        {workspace.admin && (
          <button className="primary" onClick={add}>
            <Plus />
            Add repository
          </button>
        )}
      </Heading>
      {!workspace.repositories.length && (
        <Empty>
          No repositories yet.{" "}
          {workspace.admin
            ? "Add a public GitHub repository to begin."
            : "Ask your operator for repository access."}
        </Empty>
      )}
      {workspace.repositories.map((r) => (
        <Card key={r.alias} api={api} repo={r} choose={choose} />
      ))}
    </>
  );
}
