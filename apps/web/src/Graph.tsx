import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Background,
  Controls,
  MarkerType,
  Position,
  ReactFlow,
  useNodesState,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Network } from "lucide-react";
import { root, type Scope, type Item, type Result } from "./api";
import { Busy, Empty, ErrorBox } from "./ui";
import { Preview } from "./Code";
const modes = {
  members: "Structure",
  dependencies: "Dependencies",
  impact: "Change impact",
  callers: "Callers",
  callees: "Callees",
  references: "References",
  tests: "Related tests",
  bases: "Parent classes",
};
type Mode = keyof typeof modes;
type Request = { mode: Mode; target: string; depth: number; label: string };
function Canvas({
  items,
  request,
  expand,
  ...scope
}: Scope & { items: Item[]; request: Request; expand: (item: Item) => void }) {
  const [selected, set] = useState<Item>();
  const reverse = ["impact", "callers", "references", "tests"].includes(
    request.mode,
  );
  const seen = new Map<string, Item>();
  const roots = new Set(items.filter((n) => n.depth === 1).map((n) => n.via!));
  const nodes: Node[] = [],
    edges: Edge[] = [];
  const counts = [0, 0, 0, 0, 0];
  function add(id: string, label: string, depth: number, kind: string) {
    if (nodes.some((n) => n.id === id)) return;
    nodes.push({
      id,
      data: {
        label: (
          <div title={label}>
            <small>{kind}</small>
            <div className="truncate">{label}</div>
          </div>
        ),
      },
      position: { x: depth * 320, y: counts[depth]++ * 100 },
      sourcePosition: reverse ? Position.Left : Position.Right,
      targetPosition: reverse ? Position.Right : Position.Left,
      className: depth ? "" : "origin",
    });
  }
  roots.forEach((id) =>
    add(
      id,
      request.label === "." ? scope.repo.name : request.label,
      0,
      roots.size === 1 ? "Root" : id.slice(0, 8),
    ),
  );
  items.forEach((n, i) => {
    if (!n.uid || !n.via) return;
    add(
      n.uid,
      n.kind === "File" ? n.path : n.symbol || n.path,
      n.depth!,
      n.kind || "Symbol",
    );
    seen.set(n.uid, n);
    edges.push({
      id: String(i),
      source: reverse ? n.uid : n.via,
      target: reverse ? n.via : n.uid,
      type: "smoothstep",
      label: n.relationship,
      labelStyle: { fontSize: 10 },
      markerEnd: { type: MarkerType.ArrowClosed },
      style: {
        stroke: "#567ad9",
        strokeWidth: 1.6,
        strokeDasharray: n.inferred ? "6 4" : undefined,
      },
    });
  });
  for (const n of nodes) n.position.y -= (counts[n.position.x / 320] - 1) * 50;
  const [live, , change] = useNodesState(nodes);
  return (
    <>
      <div className="canvas">
        <ReactFlow
          nodes={live}
          edges={edges}
          onNodesChange={change}
          nodesConnectable={false}
          deleteKeyCode={null}
          edgesReconnectable={false}
          onNodeClick={(_, n) => set(seen.get(n.id))}
          fitView
          minZoom={0.08}
          maxZoom={2}
        >
          <Background />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <p>
        Drag to rearrange or pan. Select a node to inspect its source. Dashed
        lines indicate inferred edges.
      </p>
      <label>
        Inspect relationship
        <select
          value={selected?.uid || ""}
          onChange={(e) => set(seen.get(e.target.value))}
        >
          <option value="">Choose a result</option>
          {Array.from(seen.values()).map((n) => (
            <option key={n.uid} value={n.uid}>
              {n.relationship} · {n.path} · {n.symbol}{" "}
              {n.inferred ? "(inferred)" : ""}
            </option>
          ))}
        </select>
      </label>
      {selected && (
        <>
          <div className="between">
            <b>
              {selected.relationship} · hop {selected.depth}
            </b>
            <button onClick={() => expand(selected)}>Explore from here</button>
          </div>
          <Preview {...scope} item={selected} />
        </>
      )}
    </>
  );
}
export function Graph(scope: Scope) {
  const { api, repo } = scope;
  const [input, set] = useState("."),
    [mode, choose] = useState<Mode>("members"),
    [depth, hops] = useState(1);
  const [request, run] = useState<Request>({
    mode,
    target: input,
    depth,
    label: input,
  });
  const { data, error, isFetching } = useQuery({
    queryKey: ["graph", repo.alias, repo.commit, request],
    queryFn: ({ signal }) =>
      api.json<Result>(
        root(repo) + "/graph",
        {
          mode: request.mode,
          target: request.target,
          depth: request.depth,
          commit: repo.commit,
          limit: 20,
        },
        signal,
      ),
  });
  return (
    <>
      <form
        className="panel row flex-wrap items-end"
        onSubmit={(e) => {
          e.preventDefault();
          run({ mode, target: input.trim(), depth, label: input.trim() });
        }}
      >
        <label className="grow">
          File, symbol or UID
          <input
            value={input}
            maxLength={1024}
            onChange={(e) => set(e.target.value)}
            placeholder=". for repository root"
          />
        </label>
        <label>
          Relationship
          <select
            aria-label="Relationship"
            value={mode}
            onChange={(e) => choose(e.target.value as Mode)}
          >
            {Object.entries(modes).map(([m, label]) => (
              <option key={m} value={m}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Hops
          <select value={depth} onChange={(e) => hops(Number(e.target.value))}>
            {[1, 2, 3, 4].map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        </label>
        <button disabled={!input.trim() || isFetching} className="primary">
          <Network />
          Explore
        </button>
      </form>
      {isFetching ? (
        <Busy />
      ) : error ? (
        <ErrorBox error={error} />
      ) : data?.items.length ? (
        <section className="panel stack">
          <h2>
            {modes[request.mode]} · {data.items.length}{" "}
            {data.items.length === 1 ? "edge" : "edges"}{" "}
            {data.next_offset ? "(first 20)" : ""}
          </h2>
          <Canvas
            {...scope}
            key={JSON.stringify(request)}
            items={data.items}
            request={request}
            expand={(item) => {
              set(item.uid!);
              run({
                target: item.uid!,
                label: item.symbol || item.path,
                depth,
                mode,
              });
            }}
          />
        </section>
      ) : (
        <Empty>
          No edges found. Try Structure with . or a file path, or Callers with a
          function name.
        </Empty>
      )}
    </>
  );
}
