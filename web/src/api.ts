export type Profile = {
  model: string;
  effort: string;
  enabled: boolean;
  guidance: string;
};
export type Provider =
  | "chatgpt"
  | "ollama"
  | "lmstudio"
  | "anthropic"
  | "claude_cli"
  | "openrouter"
  | "xai";
export const providerNames = {
  chatgpt: "ChatGPT",
  ollama: "Ollama",
  lmstudio: "LM Studio",
  anthropic: "Claude",
  claude_cli: "Claude Code CLI",
  openrouter: "OpenRouter",
  xai: "Grok",
};
export const paid = (p: Provider) =>
  ["anthropic", "claude_cli", "openrouter", "xai"].includes(p);
export type Connection = { provider: Provider; model: string; effort: string };
export function destination(c: Connection) {
  return (
    providerNames[c.provider] +
    " · " +
    pretty(c.model) +
    (c.provider === "chatgpt" || (paid(c.provider) && c.effort !== "default")
      ? " · " + c.effort + " effort"
      : "") +
    (paid(c.provider)
      ? " (API charges may apply)"
      : c.provider === "chatgpt"
        ? " (ChatGPT allowance)"
        : " (local server)")
  );
}
export const thresholds = ["Low", "Medium", "High", "Critical"] as const;
export type Threshold = (typeof thresholds)[number];
export type Settings = {
  blockAt: Threshold;
  secondary?: Connection | null;
  provider: Provider;
  model: string;
  effort: string;
  calls: number;
  retries: number;
  timeout: number;
  parallel: number;
  profiles: Record<string, Profile>;
};
export type Health = {
  provider: Provider;
  reachable: boolean;
  authenticated: boolean;
  installed: boolean;
  models: Record<string, string[]>;
  names?: Record<string, string>;
  defaults?: Record<string, string>;
  discovery?: string;
  cliSource?: string;
  manual?: string[];
  credential?: {
    source: string;
    storage: string;
    saved: boolean;
    storageError: string;
  };
  version: string;
  docker: boolean;
  webDocker?: boolean;
  javaDocker?: boolean;
  dockerTarget?: string;
  dockerStatus?: string;
  dockerConnected?: boolean;
};
export type Project = {
  id: string;
  name: string;
  path: string;
  sample: boolean;
  head?: string;
  localVersion?: string;
  backup?: string;
  pendingLocal?: string;
  github?: boolean;
  authenticated?: boolean;
  revision?: string;
  imported?: number;
  includeUntracked?: boolean;
};
export type Triage = {
  state: string;
  reason: string;
  assignee: string;
  expires?: number;
  expired: boolean;
  version: number;
};
export type Finding = {
  issueKey?: string;
  triage?: Triage;
  id: string;
  title: string;
  severity: string;
  line: number;
  path: string;
  status: string;
  origin: string;
  role: string;
  impact: string;
  fix: string;
  evidence: string;
  explanation: string;
  review?: string;
  secondReview?: string;
  fixedBy?: string;
  fixSize: string;
  caution: string;
  carriedFrom?: string;
  dependency?: boolean;
  unlocated?: boolean;
  unreviewed?: boolean;
  afterFix?: { audit: string; issue: string; title: string; run: string };
};
export type SavedTest = {
  id: string;
  audit: string;
  input: string;
  expected: string;
  source: string;
  observed: string;
  approvedAt: number;
};
export type Scope = {
  maskedPython?: boolean;
  ruleMenu?: Record<string, { paths: string[]; rules: string[] }>;
  saved?: Omit<SavedTest, "source">[];
  coverage?: Record<string, string>;
  paths: string[];
  scope: string;
  policy?: string;
  excluded: number;
  exclusions?: Record<string, number>;
};
export type Test = {
  name: string;
  state: string;
  summary: string;
  cases?: Record<string, { name: string; outcome: string }>;
};
export type Run = {
  findingTasks?: Record<string, string>;
  timeline?: {
    event: number;
    elapsed: number;
    changes: Record<
      string,
      {
        state: string;
        seconds: number;
        startedOffset?: number;
        attempts?: number;
      }
    >;
    usage: number;
    findings: number;
  }[];
  reviewStats?: {
    candidates: number;
    reviewed: number;
    paired: number;
    disagreements: number;
    rejected: number;
  };
  scopeDigest?: string;
  brief?: boolean;
  retained?: Omit<SavedTest, "source">[];
  webCheck?: string;
  javaCheck?: boolean;
  executePython?: boolean;
  generatedTests?: boolean;
  openCount?: number;
  id: string;
  name: string;
  project: string;
  mode: string;
  head?: string;
  localVersion?: string;
  fix?: {
    audit: string;
    issue: string;
    issueKey?: string;
    title: string;
    size: string;
    outcome: string;
    notes: string;
    reviews: { name: string; summary: string; resolved: boolean }[];
  };
  started: number;
  state: string;
  error: string;
  calls: number;
  resumeExtra?: number | null;
  resumeConsent?: string | null;
  duration: number;
  settings: Settings;
  findings: Finding[];
  events: { at: number; message: string }[];
  benchmark: boolean;
  revision?: string;
  incremental: boolean;
  limitations?: string[];
  coverage?: Record<string, string>;
  delta?: {
    added: number;
    persistent: number;
    carried: number;
    resolved: number;
    outOfScope: number;
    unconfirmed: number;
  };
  tasks: {
    ranges?: Record<
      string,
      { firstLine: number; lastLine: number; totalLines: number }
    >;
    name: string;
    parents: string[];
    role?: string;
    provider?: Provider;
    seconds: number;
    startedOffset?: number;
    attempts?: number;
    effort?: string;
    model: string;
    state: string;
  }[];
  usage: {
    name: string;
    model: string;
    provider?: Provider;
    effort?: string;
    reportedModel?: string;
    attempt?: number;
    cliVersion?: string;
    cliSource?: string;
    input_tokens?: number;
    output_tokens?: number;
    cached_input_tokens?: number;
  }[];
  strategy: string;
  architecture: {
    files?: number;
    inScope?: number;
    tests?: number;
    languages?: Record<string, number>;
    manifests?: string[];
    skipped?: number;
  };
  generated: string;
  tests: Test[];
  patches: {
    id: string;
    path: string;
    before: string;
    after: string;
    rationale: string;
    state: string;
    test?: Test;
    comparison?: string;
    diff: string;
  }[];
  metrics: {
    precision: number | null;
    recall: number;
    falsePositive: number;
    hits: number;
    false: number;
    targets: number;
  };
};
export type State = {
  version: string;
  configVersion: string;
  benchmarkVersion: string;
  settingsVersion: string;
  projects: Project[];
  runs: Run[];
  settings: Settings;
  skills: Record<string, string>;
};
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const response = await fetch(
    "/api/" + path,
    body === undefined
      ? { signal }
      : {
          method: "POST",
          signal,
          headers: {
            "Content-Type": "application/json",
            "X-CyberShell": "local",
          },
          body: JSON.stringify(body),
        },
  );
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail;
    throw new ApiError(
      response.status,
      typeof detail === "string"
        ? detail
        : (detail?.[0]?.msg ?? "Request failed. Check the local server."),
    );
  }
  return response.json();
}
export function sameSource(a: Project | Run, b: Project | Run) {
  return (
    (a.head ?? null) === (b.head ?? null) &&
    (a.revision ?? null) === (b.revision ?? null) &&
    (a.localVersion ?? null) === (b.localVersion ?? null)
  );
}

export function download(text: string, name: string) {
  const el = document.createElement("a");
  el.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  el.download = name;
  el.click();
  setTimeout(() => URL.revokeObjectURL(el.href), 500);
}
export const alive = (r: Run) => ["Running", "Queued"].includes(r.state);
export const active = (r: Run) =>
  r.findings.filter(
    (f) => f.status !== "Rejected" && f.status !== "Fixed" && !deferred(f),
  );
export const deferred = (f: Finding) =>
  !!f.triage &&
  ["Dismissed", "Risk accepted"].includes(f.triage.state) &&
  !!f.triage.expires &&
  f.triage.expires * 1000 > Date.now();
export const date = (s: number) =>
  new Date(s * 1000).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
export const pretty = (model: string) =>
  model.replace(
    /^gpt-(\d+(?:\.\d+)?)-(\w)(.*)$/i,
    (_, v, c, s) => "GPT-" + v + " " + c.toUpperCase() + s,
  );
export const pct = (n: number | null) =>
  n == null ? "—" : Math.round(n * 1000) / 10 + "%";
export const duration = (r: Run) =>
  r.duration < 1
    ? Math.round(r.duration * 1000) + " ms"
    : r.duration.toFixed(1) + "s";
export const tokens = (r: Run) => {
  const measured = r.usage.filter(
    (e) => e.input_tokens != null && e.output_tokens != null,
  );
  if (!measured.length) return "—";
  const total = measured.reduce(
    (s, e) => s + e.input_tokens! + e.output_tokens!,
    0,
  );
  return (
    total.toLocaleString() + (measured.length < r.calls ? " (partial)" : "")
  );
};
