import { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Code2,
  Database,
  FileCode2,
  FileText,
  GitPullRequest,
  Network,
  RefreshCw,
  Search,
  Waypoints,
  X,
} from "lucide-react";
import {
  active,
  alive,
  api,
  type Project,
  type Run,
  type Finding,
} from "./api";
import { Icon, levels } from "./components";
import { GraphStage, type Wire } from "./GraphStage";
import { GraphFindings } from "./GraphFindings";

type FileInfo = { path: string; language: string; note?: string };
type Link = Wire & { line: number };
type Graph = {
  files: FileInfo[];
  links: Link[];
  scope: string;
  matchesAudit: boolean | null;
  truncated: boolean;
};
const limit = 18;
const basename = (name: string) => name.split("/").at(-1)!;

function fileStyle(language: string) {
  switch (language) {
    case "Python":
      return { icon: FileCode2, color: "blue" };
    case "Java":
      return { icon: FileCode2, color: "orange" };
    case "JavaScript":
    case "TypeScript":
      return { icon: Code2, color: "violet" };
    case "SQL":
      return { icon: Database, color: "green" };
    default:
      return { icon: FileText, color: "green" };
  }
}

// Each cycle gets a deterministic first node. Its return edge stays visible.
function columns(paths: string[], links: Link[]) {
  const pending = new Set(links.flatMap((l) => [l.source, l.target]));
  const singles = paths.filter((p) => !pending.has(p));
  const groups: string[][] = [];
  while (pending.size) {
    const targets = new Set(
      links.filter((l) => pending.has(l.source)).map((l) => l.target),
    );
    const roots = paths.filter((p) => pending.has(p) && !targets.has(p));
    if (!roots.length) roots.push(paths.find((p) => pending.has(p))!);
    for (const p of roots) pending.delete(p);
    groups.push(roots);
  }
  return { groups, singles };
}

function index(links: Link[], by: "source" | "target") {
  const map = new Map<string, Link[]>();
  for (const link of links) {
    const key = link[by];
    if (!map.has(key)) map.set(key, []);
    map.get(key)!.push(link);
  }
  return map;
}

// Follow the reverse edges to include indirect importers exactly once.
function importers(root: string, reverse: Map<string, Link[]>) {
  const seen = new Set([root]);
  for (const path of seen)
    for (const { source } of reverse.get(path) || []) seen.add(source);
  return seen;
}

export function RepositoryGraph({
  project,
  route,
  runs,
  live,
  refresh,
}: {
  project: Project;
  route: string;
  runs: Run[];
  live: boolean;
  refresh: () => void;
}) {
  const query = new URLSearchParams(route.split("?")[1]),
    audit = query.get("audit") || "",
    initial = query.get("file") || "";
  const [data, setData] = useState<Graph>(),
    [error, fail] = useState(""),
    [revision, reload] = useState(0);
  const [name, choose] = useState(initial),
    [root, trace] = useState(query.get("impact") === "1" ? initial : "");
  const [search, type] = useState(""),
    [language, setLanguage] = useState(""),
    [severity, setSeverity] = useState(""),
    [page, turn] = useState(0);
  const base = "#Repositories/" + project.id;
  const source = (file: string, line?: number) =>
    base +
    "?" +
    new URLSearchParams({
      file,
      ...(audit ? { audit } : {}),
      ...(line ? { line: String(line) } : {}),
    });
  const run = runs.find(
    (r) =>
      r.project === project.id &&
      (audit
        ? r.id === audit
        : !r.fix &&
          !r.benchmark &&
          (alive(r) ||
            ["Completed", "Partial", "Inconclusive"].includes(r.state))),
  );
  // A repair can gain an isolated copy after opening this screen.
  const pinnedScope = audit ? run?.scopeDigest : undefined;
  const candidate = audit && run?.fix ? run.patches.length : 0;
  useEffect(() => {
    const ctrl = new AbortController();
    setData(undefined);
    fail("");
    api<Graph>(
      "projects/" +
        project.id +
        "/graph" +
        (audit ? "?" + new URLSearchParams({ audit }) : ""),
      undefined,
      ctrl.signal,
    )
      .then((value) => {
        if (!ctrl.signal.aborted) setData(value);
      })
      .catch((e) => {
        if (!ctrl.signal.aborted) fail(e.message);
      });
    return () => ctrl.abort();
  }, [
    project.id,
    project.head,
    pinnedScope,
    candidate,
    project.localVersion,
    project.backup,
    project.pendingLocal,
    project.revision,
    audit,
    revision,
  ]);
  const forward = useMemo(() => index(data?.links || [], "source"), [data]);
  const reverse = useMemo(() => index(data?.links || [], "target"), [data]);
  const impact = useMemo(
    () =>
      root && data?.files.some((f) => f.path === root)
        ? importers(root, reverse)
        : null,
    [root, data, reverse],
  );
  const reset = () => {
    type("");
    setLanguage("");
    setSeverity("");
    turn(0);
    trace("");
  };
  const jump = (id: string) => {
    if (!visible.has(id)) {
      reset();
      turn(Math.floor(ordered.findIndex((f) => f.path === id) / limit));
    }
    choose(id);
  };
  const back = (
    <div className="row wrap">
      <a
        className="link source-back"
        href={audit ? "#" + audit : "#Repositories"}
      >
        <ArrowLeft />
        {audit ? "Back to audit" : "All repositories"}
      </a>
      <div className="inline wrap">
        {run && !audit && (
          <a className="link inline" href={"#" + run.id}>
            {alive(run) ? "Live workflow" : "Latest audit"}
            <ArrowRight size={14} />
          </a>
        )}
        <button
          onClick={() => {
            reload(revision + 1);
            refresh();
          }}
          disabled={!data && !error}
        >
          <RefreshCw />
          Refresh
        </button>
      </div>
    </div>
  );
  if (error || !data)
    return (
      <div className="stack">
        {back}
        {error ? (
          <p className="warning" role="alert">
            {error}
          </p>
        ) : (
          <p role="status">Mapping local imports…</p>
        )}
      </div>
    );
  const matched =
    run && (audit ? data.matchesAudit : data.scope === run.scopeDigest);
  const indexing =
    run &&
    alive(run) &&
    !run.tasks.some((t) => t.name === "Inventory" && t.state === "Completed");
  const issues = new Map<string, Finding[]>();
  if (matched)
    for (const f of active(run)) {
      if (!issues.has(f.path)) issues.set(f.path, []);
      issues.get(f.path)!.push(f);
    }
  const checking = new Set(
    matched && live && alive(run)
      ? run.tasks.flatMap((t) =>
          t.state === "Running" ? Object.keys(t.ranges || {}) : [],
        )
      : [],
  );
  const connected = (p: string) =>
    (forward.get(p)?.length || 0) + (reverse.get(p)?.length || 0);
  const ordered = [...data.files].sort(
    (a, b) =>
      Number(b.path === initial) - Number(a.path === initial) ||
      connected(b.path) - connected(a.path),
  );
  const matches = ordered.filter(
    (f) =>
      (!impact || impact.has(f.path)) &&
      (!language || f.language === language) &&
      (!severity ||
        issues
          .get(f.path)
          ?.some((i) => severity === "all" || i.severity === severity)) &&
      f.path.toLowerCase().includes(search.toLowerCase().trim()),
  );
  if (impact)
    matches.sort((a, b) => Number(b.path === root) - Number(a.path === root));
  const pages = Math.ceil(matches.length / limit),
    current = Math.max(0, Math.min(page, pages - 1));
  const files = matches.slice(current * limit, (current + 1) * limit);
  const visible = new Set(files.map((f) => f.path));
  const selected = files.find((f) => f.path === name) || files[0];
  const path = selected?.path,
    from = forward.get(path) || [],
    to = reverse.get(path) || [];
  const shown = data.links.filter(
    (l) => visible.has(l.source) && visible.has(l.target),
  );
  const dense = shown.length > 60;
  const links = dense
    ? shown.filter((l) => l.source === path || l.target === path)
    : shown;
  const patches = matched && audit ? run.patches : [];
  const edited = new Set(patches.map((p) => p.path));
  const dots = files.map((f) => {
    const list = issues.get(f.path) || [];
    return {
      id: f.path,
      title: basename(f.path),
      caption: checking.has(f.path)
        ? "Reviewing"
        : impact && root === f.path
          ? "Change target"
          : edited.has(f.path)
            ? "Patch · " + f.language
            : f.language,
      ...fileStyle(f.language),
      ...(edited.has(f.path) ? { icon: GitPullRequest, color: "violet" } : {}),
      count: list.length,
      urgent: list.some((i) => ["Critical", "High"].includes(i.severity)),
      live: checking.has(f.path),
    };
  });
  const relations = (
    title: string,
    items: Link[],
    key: "source" | "target",
  ) => (
    <div className="viz-block">
      <h4>
        {title} · {items.length}
      </h4>
      {items.map((l) => (
        <div key={l[key]} className="viz-relation">
          <button className="viz-link" onClick={() => jump(l[key])}>
            {l[key]}
          </button>
          <a
            className="link"
            title={"Open import in " + l.source}
            href={source(l.source, l.line)}
          >
            L{l.line}
          </a>
        </div>
      ))}
    </div>
  );
  const filters = !!(search || severity || language);
  return (
    <div className="stack">
      {back}
      <section
        className="card viz-card repo-graph"
        aria-label="Dependency graph"
      >
        <div className="viz-head">
          <div className="viz-heading">
            <Icon icon={Network} />
            <div>
              <h3>Dependency graph</h3>
              <small>
                {data.files.length} files · {data.links.length} local{" "}
                {data.links.length === 1 ? "import" : "imports"}
                {matched
                  ? " · " +
                    Array.from(issues.values()).flat().length +
                    " active findings"
                  : ""}
              </small>
            </div>
          </div>
          <div className="viz-filters">
            <label>
              <Search />
              <input
                aria-label="Search graph files"
                placeholder="Find a file…"
                type="search"
                value={search}
                onChange={(e) => {
                  type(e.target.value);
                  turn(0);
                }}
              />
            </label>
            <select
              aria-label="Graph language"
              value={language}
              onChange={(e) => {
                setLanguage(e.target.value);
                turn(0);
              }}
            >
              <option value="">All languages</option>
              {Array.from(new Set(data.files.map((f) => f.language)))
                .sort()
                .map((l) => (
                  <option key={l}>{l}</option>
                ))}
            </select>
            <select
              aria-label="Finding severity"
              value={severity}
              onChange={(e) => {
                setSeverity(e.target.value);
                turn(0);
              }}
            >
              <option value="">All files</option>
              <option value="all">With findings</option>
              {levels.map((l) => (
                <option key={l}>{l}</option>
              ))}
            </select>
          </div>
        </div>
        {matched === false && !indexing && (
          <div className="viz-note">
            Source differs from this audit. Findings are hidden until the
            versions match.
          </div>
        )}
        {data.truncated && (
          <div className="viz-note">
            Graph limit reached. Connections and change impact may be
            incomplete.
          </div>
        )}
        {initial && !data.files.some((f) => f.path === initial) && (
          <div className="viz-note">
            The requested file is unavailable in this snapshot.
          </div>
        )}
        {(impact || filters || pages > 1 || dense) && (
          <div className="viz-tools">
            {impact && (
              <strong title={root}>
                Potential impact · {basename(root)} · {impact.size - 1} other{" "}
                {impact.size === 2 ? "file" : "files"}
              </strong>
            )}
            <small>
              {matches.length} of {data.files.length} files · {links.length}{" "}
              visible {links.length === 1 ? "link" : "links"}
              {dense ? " · Selected connections only" : ""}
            </small>
            {(filters || impact) && (
              <button className="link" onClick={reset}>
                <X />
                Show all
              </button>
            )}
            {pages > 1 && (
              <div className="inline">
                <button
                  aria-label="Previous files"
                  disabled={!current}
                  onClick={() => turn(current - 1)}
                >
                  <ChevronLeft />
                </button>
                {current + 1} / {pages}
                <button
                  aria-label="Next files"
                  disabled={current === pages - 1}
                  onClick={() => turn(current + 1)}
                >
                  <ChevronRight />
                </button>
              </div>
            )}
          </div>
        )}
        {!path ? (
          <p className="empty">
            No matching files.{" "}
            {matched
              ? "Try a different filter."
              : "Run an audit to see findings here."}
          </p>
        ) : (
          <div className="viz-main">
            <GraphStage
              {...columns(Array.from(visible), links)}
              label="Repository files"
              dots={dots}
              links={links}
              selected={path}
              choose={choose}
              trace={!!impact}
            />
            <div
              role="region"
              className="viz-details"
              aria-label="File details"
              key={path}
            >
              <div className="viz-kicker">
                {selected.language} · File inspector
              </div>
              <h3>{path}</h3>
              <div className="viz-actions">
                <a className="btn" href={source(path)}>
                  <Code2 />
                  View source
                </a>
                <button
                  aria-pressed={!!impact}
                  onClick={() => {
                    reset();
                    if (!impact) {
                      trace(path);
                      choose(path);
                    }
                  }}
                >
                  <Waypoints />
                  {impact ? "Exit trace" : "Trace impact"}
                </button>
              </div>
              {edited.has(path) && (
                <a className="viz-patch" href={"#" + audit + "/patches"}>
                  <GitPullRequest />
                  {run?.fix
                    ? "Isolated edit · Review patch"
                    : "Original source · Review proposed patch"}
                </a>
              )}
              {selected.note && <small>{selected.note}</small>}
              {impact && (
                <small>
                  Includes direct and indirect importers of {root}. Check these
                  files after a change.
                </small>
              )}
              {run && (
                <GraphFindings
                  findings={issues.get(path) || []}
                  audit={run.id}
                  title="Active findings"
                />
              )}
              {from.length > 0 && relations("Imports", from, "target")}
              {to.length > 0 && relations("Imported by", to, "source")}
              {!from.length && !to.length && (
                <small>No resolved connections in this snapshot.</small>
              )}
            </div>
          </div>
        )}
        <footer className="viz-legend">
          <span>
            <i />
            Importer <ArrowRight /> dependency
          </span>
          <span>
            <i />
            Active finding count
          </span>
          <small>
            Local imports only · Python, JS/TS and Java · Some links may be
            unresolved.
          </small>
        </footer>
      </section>
    </div>
  );
}
