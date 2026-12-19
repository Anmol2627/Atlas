export type Activity = { time: string; status: string; stage: string | null };
export type Repo = {
  alias: string;
  name: string;
  remote: boolean;
  role: "read" | "write" | "admin";
  files: number;
  symbols: number;
  chunks: number;
  branch: string | null;
  commit: string | null;
  history: { commit: string; branch: string | null; time: string }[];
  activity: Activity[];
};
export type Workspace = {
  repositories: Repo[];
  admin: boolean;
  generation: boolean;
};
export type Item = {
  path: string;
  start: number;
  end: number;
  score?: number;
  text?: string;
  symbol?: string;
  kind?: string;
  uid?: string;
  via?: string;
  depth?: number;
  relationship?: string;
  inferred?: boolean;
};
export type Result = {
  repository: string;
  commit: string;
  items: Item[];
  next_offset: number | null;
  evidence?: {
    tokens: number;
    text: string;
    citations: (Item & { repository: string; commit: string })[];
  };
  answer?: string;
  sufficient?: boolean;
};
export type Event = {
  result?: Result;
  claim?: string;
  error?: string;
  done?: boolean;
};
const messages: Record<string, string> = {
  invalid_key: "Invalid API key. Check your server configuration.",
  repository_forbidden: "Your key does not have access to this repository.",
  commit_changed: "A new commit was published. Refresh and try again.",
  reduce_page_or_range: "Response too large. Request fewer lines or results.",
  github_unavailable_or_private:
    "GitHub could not return public branches. Check the URL, network or rate limit.",
  already_registered: "This repository is already registered.",
  read_timeout: "Read timed out. Try a narrower search.",
  unpublished: "Index this repository first.",
  backend_unavailable:
    "Check the storage services and embedding configuration.",
  invalid_request: "Check the input fields and try again.",
};
export const errorText = (err: unknown) =>
  err instanceof Error ? err.message : "Request failed";
export const root = (repo: Repo) => "/v1/repositories/" + repo.alias;
export const active = (a?: Activity) =>
  !!a && ["queued", "started", "deferred", "scheduled"].includes(a.status);
export function client(token: string) {
  async function request(
    path: string,
    payload?: unknown,
    signal?: AbortSignal,
    confirm?: string,
  ) {
    const r = await fetch(path, {
      method: confirm ? "DELETE" : payload === undefined ? "GET" : "POST",
      headers: {
        "X-API-Key": token,
        ...(payload === undefined
          ? {}
          : { "Content-Type": "application/json" }),
        ...(confirm ? { "X-Confirm-Repository": confirm } : {}),
      },
      redirect: "error",
      cache: "no-store",
      signal,
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });
    if (!r.ok) {
      const code =
        (await r.json().catch(() => ({}))).error || "HTTP " + r.status;
      throw new Error(messages[code] || String(code).replaceAll("_", " "));
    }
    return r;
  }
  return {
    async json<T>(
      path: string,
      payload?: unknown,
      signal?: AbortSignal,
      confirm?: string,
    ): Promise<T> {
      return (await request(path, payload, signal, confirm)).json();
    },
    async stream(
      repo: Repo,
      query: string,
      generate: boolean,
      signal: AbortSignal,
      emit: (e: Event) => void,
    ) {
      const response = await request(
        root(repo) + "/stream",
        { query, commit: repo.commit, generate },
        signal,
      );
      if (!response.body) throw Error("No response body");
      const reader = response.body
        .pipeThrough(new TextDecoderStream())
        .getReader();
      let buffer = "";
      while (true) {
        const chunk = await reader.read();
        if (chunk.done) throw Error("Stream interrupted");
        buffer += chunk.value;
        const parts = buffer.split("\n");
        buffer = parts.pop()!;
        for (const line of parts) {
          if (!line.trim()) continue;
          const event: Event = JSON.parse(line);
          if (event.error) throw Error(event.error);
          if (event.done) {
            await reader.cancel();
            return;
          }
          emit(event);
        }
      }
    },
  };
}
export type Api = ReturnType<typeof client>;
export type Scope = { api: Api; repo: Repo };
