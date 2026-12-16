import {
  PullReview,
  ProjectChecks,
  SavedTests,
  ScopeFiles,
} from "./ReviewTools";
import { ModelFields, UsageModels, listed } from "./ModelFields";
import { Workspace, ExportButton } from "./Actions";
import { destination, paid } from "./api";
import { Activity } from "./Activity";
import { CliVersions } from "./CliVersions";
import { ConnectionPanel, SecondReviewer } from "./ConnectionPanel";
import { providerNames } from "./api";
import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowRight,
  ArrowUpRight,
  Bell,
  Boxes,
  ChartNoAxesCombined,
  Check,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  CircleHelp,
  Cpu,
  Code2,
  FolderGit2,
  Gauge,
  LayoutDashboard,
  PanelLeft,
  Play,
  Plus,
  Radar,
  Cloud,
  ScanLine,
  Search,
  Settings2,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Terminal,
  Upload,
  type LucideIcon,
} from "lucide-react";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-mono/latin-400.css";
import {
  api,
  active,
  alive,
  date,
  duration,
  pretty,
  tokens,
  pct,
  type State,
  type Settings,
  type Run,
  type Health,
} from "./api";
import { Art } from "./Art";
import { Storage } from "./Storage";
import "./styles.css";
import "./source.css";
import { Source } from "./Source";
import { roles, Badge, Icon, Modal, Severity } from "./components";
import { Findings, AuditView } from "./AuditView";
const nav: Record<string, LucideIcon> = {
  Overview: LayoutDashboard,
  Repositories: FolderGit2,
  Audits: ScanLine,
  Findings: ShieldAlert,
  Agents: Boxes,
  Benchmarks: ChartNoAxesCombined,
  Usage: Gauge,
  Settings: Settings2,
};
const descriptions: Record<string, string> = {
  Overview: "Monitor your repositories, audits, and agent activity.",
  Repositories: "Browse source code, run audits, and import Trivy reports.",
  Audits: "Review past runs or follow an audit in progress.",
  Findings: "Explore observations from every audit, including rejected claims.",
  Agents: "Customize the instructions and model for each role.",
  Settings: "Connect models and set execution limits for future audits.",
  Benchmarks: "Compare detection on the same four-file sample repository.",
  Usage: "Track measured model usage and execution budgets.",
};
function App() {
  const [data, set] = useState<State>(),
    [health, setHealth] = useState<Health>(),
    [comparison, setComparison] = useState<Run[]>([]);
  const [route, setRoute] = useState(location.hash.slice(1) || "Overview"),
    [modal, show] = useState(""),
    [error, fail] = useState(""),
    [notice, notify] = useState(""),
    [busy, wait] = useState(false);
  const [collapsed, collapse] = useState(false),
    [mobile, mobileNav] = useState(false),
    [draft, edit] = useState<Settings>(),
    [q, search] = useState("");
  const [project, choose] = useState(""),
    [mode, select] = useState("Standard"),
    [budget, limit] = useState(7),
    [incremental, inc] = useState(false),
    [tests, test] = useState(false),
    [generatedTests, allowGenerated] = useState(false),
    [javaCheck, setJava] = useState(false),
    [webCheck, setWeb] = useState("off"),
    [savedTests, setSaved] = useState<string[]>([]),
    [consent, agree] = useState(false),
    [scope, setScope] = useState<import("./api").Scope>(),
    [scopeError, scopeFail] = useState(""),
    [includeUntracked, setExtras] = useState(false),
    [github, remote] = useState(false),
    [recheck, ping] = useState(0),
    [path, setPath] = useState("");
  useEffect(() => {
    agree(false);
    allowGenerated(false);
  }, [
    data?.settingsVersion,
    data?.projects.find((p) => p.id === project)?.head,
    data?.projects.find((p) => p.id === project)?.revision,
  ]);
  useEffect(() => {
    setScope(undefined);
    allowGenerated(false);
    setSaved([]);
    setWeb("off");
    setJava(false);
    test(false);
    scopeFail("");
    if (modal !== "New audit" || !project) return;
    let live = true;
    api<import("./api").Scope>("projects/" + project + "/scope")
      .then((s) => {
        if (live) setScope(s);
      })
      .catch((e) => {
        if (live) scopeFail(e.message);
      });
    return () => {
      live = false;
    };
  }, [project, modal]);
  const requestId = useRef(0);
  const refresh = async () => {
    const id = ++requestId.current;
    const view = location.hash.slice(1);
    const parameters = new URLSearchParams({ compact: "true" });
    if (/^[a-f0-9]{12}$/.test(view.split("/")[0]))
      parameters.set("focus", view.split("/")[0]);
    if (view === "Findings" || view.startsWith("History/"))
      parameters.set(
        "history",
        String(Math.max(0, parseInt(view.split("/")[1]) || 0)),
      );
    try {
      const next = await api<State>("state?" + parameters);
      if (id === requestId.current) set(next);
    } catch (e) {
      if (id === requestId.current) fail((e as Error).message);
    }
  };
  const provider = draft?.provider ?? data?.settings.provider;
  useEffect(() => {
    if (!provider) return;
    let live = true;
    setHealth(undefined);
    api<Health>("runtime?provider=" + provider)
      .then((h) => {
        if (live) setHealth(h);
      })
      .catch((e) => {
        if (live) fail(e.message);
      });
    return () => {
      live = false;
    };
  }, [
    provider,
    recheck,
    route === "Usage" || route === "Agents" || route === "Settings"
      ? route
      : "",
  ]);
  useEffect(() => {
    if (!["Settings", "Usage", "Agents"].includes(route)) return;
    let last = Date.now();
    const check = () => {
      if (Date.now() - last > 60000) {
        last = Date.now();
        ping((v) => v + 1);
      }
    };
    window.addEventListener("focus", check);
    return () => window.removeEventListener("focus", check);
  }, [route]);
  const open = (name: string) => {
    fail("");
    if (name === "Import repository") {
      remote(false);
      setExtras(false);
      setPath("");
    }
    show(name);
    search("");
    agree(false);
  };
  const go = (name: string) => {
    location.hash = name;
    open("");
    mobileNav(false);
  };
  useEffect(() => {
    refresh();

    api<Run[]>("comparison")
      .then(setComparison)
      .catch((e) => fail(e.message));
    const hash = () => {
      const next = location.hash.slice(1) || "Overview";
      setRoute(next);
      if (
        next === "Findings" ||
        next.startsWith("History/") ||
        /^[a-f0-9]{12}$/.test(next.split("/")[0])
      )
        refresh();
      window.scrollTo(0, 0);
    };
    const keys = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        open("Search");
      }
      if (e.key === "Escape") {
        open("");
        mobileNav(false);
      }
    };
    addEventListener("hashchange", hash);
    addEventListener("keydown", keys);
    return () => {
      removeEventListener("hashchange", hash);
      removeEventListener("keydown", keys);
    };
  }, []);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => notify(""), 3500);
    return () => clearTimeout(t);
  }, [notice]);
  useEffect(() => {
    const times = (data?.runs || [])
      .flatMap((r) => r.findings.map((f) => f.triage))
      .filter((t) => t?.expires && !t.expired)
      .map((t) => t!.expires! * 1000);
    if (!times.length) return;
    const timer = window.setTimeout(
      refresh,
      Math.min(
        2_000_000_000,
        Math.max(1000, Math.min(...times) - Date.now() + 200),
      ),
    );
    return () => clearTimeout(timer);
  }, [data]);
  const running = data?.runs.find(alive)?.id;
  useEffect(() => {
    if (!running) return;
    const stream = new EventSource("/api/audits/" + running + "/events");
    stream.onmessage = (e) => {
      const r: Run = JSON.parse(e.data);
      set(
        (old) =>
          old && { ...old, runs: old.runs.map((a) => (a.id === r.id ? r : a)) },
      );
      if (!alive(r)) {
        stream.close();
        refresh();
      }
    };
    stream.onerror = () => {
      if (stream.readyState === EventSource.CLOSED) refresh();
    };
    return () => stream.close();
  }, [running]);
  useEffect(() => {
    if (data) edit(structuredClone(data.settings));
  }, [route, data?.settingsVersion]);
  if (!data || !draft)
    return (
      <div className="splash">
        <img width="42" src="/mark.svg" />
        {error || "Opening CyberShell…"}
      </div>
    );
  const { runs, projects, settings } = data,
    profiles = settings.profiles;
  const detail = runs.find((r) => r.id === route.split("/finding/")[0]);
  const source = projects.find(
    (p) => route.split("?")[0] === "Repositories/" + p.id,
  );
  const viewedRevision =
    runs.find(
      (r) =>
        r.project === source?.id &&
        r.id === new URLSearchParams(route.split("?")[1]).get("audit"),
    )?.revision ?? source?.revision;
  const page = detail
    ? "Audits"
    : source
      ? "Repositories"
      : route.startsWith("Audits/")
        ? "Audits"
        : route.startsWith("Findings/") || route.startsWith("History/")
          ? "Findings"
          : nav[route]
            ? route
            : "Overview";
  const latest = runs.filter(
    (r, i) =>
      !r.benchmark &&
      !r.fix &&
      ["Completed", "Partial", "Inconclusive"].includes(r.state) &&
      runs.findIndex(
        (a) =>
          a.project === r.project &&
          ["Completed", "Partial", "Inconclusive"].includes(a.state) &&
          !a.benchmark &&
          !a.fix,
      ) === i,
  );
  const findings = latest.flatMap(active);
  const enabled = Object.values(profiles).filter((p) => p.enabled).length;
  const current = projects.find((p) => p.id === project);
  const newAudit = (id?: string) => {
    choose(id || projects[0]?.id);
    limit(settings.calls);
    inc(false);
    test(false);
    select("Standard");
    open("New audit");
  };
  const agent = (role: string) => {
    edit(structuredClone(settings));
    open(role);
  };
  const run = async (fn: () => Promise<void>) => {
    wait(true);
    fail("");
    try {
      await fn();
      await refresh();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  };
  const action = (url: string, obj: unknown) =>
    run(async () => {
      await api(url, obj);
    });
  const start = (bench?: string) =>
    run(async () => {
      const result = await api<{ id: string }>(
        "audits",
        bench
          ? { project: "sample", mode: bench, benchmark: true, consent: true }
          : {
              project,
              mode,
              calls: budget,
              incremental,
              tests,
              generatedTests: tests && mode !== "Quick" && generatedTests,
              savedTests: tests ? savedTests : [],
              webCheck,
              javaCheck,
              consent,
              settingsVersion: data.settingsVersion,
              sourceScope: scope?.scope,
              sourceHead: current?.head,
              sourceRevision: current?.revision,
            },
      );
      go(result.id);
    });
  const save = () =>
    run(async () => {
      await api("settings", draft);
      open("");
      notify("Settings saved for future audits");
    });
  const local = draft.provider !== "chatgpt";
  const fields = (role?: string) => {
    const value = role ? draft.profiles[role] : draft;
    const patch = (field: string, v: string | boolean) =>
      edit(
        role
          ? {
              ...draft,
              profiles: {
                ...draft.profiles,
                [role]: { ...draft.profiles[role], [field]: v },
              },
            }
          : { ...draft, [field]: v },
      );
    return (
      <>
        <ModelFields
          key={draft.provider + (role || "")}
          provider={draft.provider}
          refresh={() => ping((v) => v + 1)}
          model={value.model}
          effort={value.effort}
          health={health}
          inherited={role ? draft : undefined}
          onChange={(model, effort) =>
            edit(
              role
                ? {
                    ...draft,
                    profiles: {
                      ...draft.profiles,
                      [role]: { ...draft.profiles[role], model, effort },
                    },
                  }
                : { ...draft, model, effort },
            )
          }
        />
        {role && (
          <>
            <label>
              Additional instructions
              <textarea
                rows={4}
                maxLength={1200}
                value={draft.profiles[role].guidance}
                onChange={(e) => patch("guidance", e.target.value)}
                placeholder="Add a project-specific focus…"
              />
            </label>
            {!["Orchestrator", "Verification"].includes(role) && (
              <label className="check">
                <input
                  type="checkbox"
                  checked={draft.profiles[role].enabled}
                  onChange={(e) => patch("enabled", e.target.checked)}
                />
                Enable this role when relevant
              </label>
            )}
            <details>
              <summary>
                Built-in skill <ChevronDown />
              </summary>
              <p>{data.skills[role]}</p>
            </details>
          </>
        )}
        <small>
          {paid(draft.provider)
            ? "Check pricing and data handling with your API provider before sharing code."
            : local
              ? "Only use a trusted local server. CyberShell won’t switch to ChatGPT if the server is unavailable."
              : "Saving approves this model and effort for future audits. Higher effort can use more ChatGPT allowance."}
        </small>
      </>
    );
  };
  const pageNumber = Math.max(0, parseInt(route.split("/")[1]) || 0);
  const historyPage = (view: string) =>
    runs.length > 15 && (
      <div className="row wrap history-pages">
        <small>
          Audits {pageNumber * 15 + 1}–
          {Math.min(runs.length, (pageNumber + 1) * 15)} of {runs.length}
        </small>
        <div className="inline">
          <button
            disabled={!pageNumber}
            onClick={() =>
              go(
                pageNumber === 1
                  ? view === "History"
                    ? "Findings"
                    : view
                  : view + "/" + (pageNumber - 1),
              )
            }
          >
            Newer
          </button>
          <button
            disabled={(pageNumber + 1) * 15 >= runs.length}
            onClick={() => go(view + "/" + (pageNumber + 1))}
          >
            Older
          </button>
        </div>
      </div>
    );
  const table = (list: Run[], title: string, short = false) => (
    <section className="card table">
      <div className="row">
        <h3>{title}</h3>
        {short && (
          <button className="link" onClick={() => go("Audits")}>
            View all <ArrowRight />
          </button>
        )}
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "Repository",
                "Mode",
                "Status",
                "Findings",
                "Duration",
                "Started",
                "",
              ].map((v) => (
                <th key={v}>{v}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {list.map((r) => (
              <tr
                key={r.id}
                tabIndex={0}
                onClick={() => go(r.id)}
                onKeyDown={(e) => e.key === "Enter" && go(r.id)}
              >
                <td>
                  <div className="inline">
                    <FolderGit2 />
                    {r.name}
                    {r.project === "sample" && (
                      <span className="tag">Sample</span>
                    )}
                  </div>
                </td>
                <td>{r.mode}</td>
                <td>
                  <Badge>{r.state}</Badge>
                </td>
                <td>{r.openCount ?? active(r).length}</td>
                <td>{duration(r)}</td>
                <td>{date(r.started)}</td>
                <td>
                  <ChevronRight />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
  const menu = (items: string[]) =>
    items.map((name) => {
      const I = nav[name];
      return (
        <button
          key={name}
          title={name}
          className={page === name ? "selected" : ""}
          onClick={() => go(name)}
        >
          <I />
          <span>{name}</span>
          {name === "Findings" && findings.length > 0 && (
            <b>{findings.length}</b>
          )}
        </button>
      );
    });
  const stats: [string, number, LucideIcon, string, string][] = [
    ["Repositories", projects.length, FolderGit2, "blue", "Repositories"],
    ["Total audits", runs.length, Radar, "violet", "Audits"],
    ["Latest findings", findings.length, ShieldAlert, "orange", "Findings"],
    [
      "Verified",
      findings.filter((f) => f.status === "Verified").length,
      CircleCheck,
      "mint",
      "Findings",
    ],
  ];
  const available = listed(health, settings);
  return (
    <Workspace.Provider
      value={{
        data,
        refresh,
        docker: !!health?.docker,
        webDocker: !!health?.webDocker,
        javaDocker: !!health?.javaDocker,
        go,
      }}
    >
      <div
        className={
          "app " + (collapsed ? "compact " : "") + (mobile ? "mobile" : "")
        }
      >
        {mobile && <div className="veil" onClick={() => mobileNav(false)} />}
        <aside>
          <div className="brand" onClick={() => go("Overview")}>
            <img src="/mark.svg" />
            <span>CyberShell</span>
          </div>
          <nav>
            <small>Workspace</small>
            {menu(["Overview", "Repositories", "Audits", "Findings"])}
            <small>Intelligence</small>
            {menu(["Agents", "Benchmarks", "Usage"])}
          </nav>
          <nav className="bottom">
            {menu(["Settings"])}
            <button title="Help" onClick={() => open("Quick guide")}>
              <CircleHelp />
              <span>Help &amp; guide</span>
            </button>
          </nav>
          <button className="account" onClick={() => go("Settings")}>
            <span className="avatar">
              <Terminal />
            </span>
            <span>
              <strong>Local workspace</strong>
              <small>
                <i className="dot" />
                Server online
              </small>
            </span>
            <ChevronDown />
          </button>
        </aside>
        <div className="shell">
          <header>
            <button
              className="bare panel"
              aria-label="Toggle sidebar"
              onClick={() =>
                innerWidth <= 800 ? mobileNav(!mobile) : collapse(!collapsed)
              }
            >
              <PanelLeft />
            </button>
            <span className="divider" />
            <span className="crumb">Workspace</span>
            <ChevronRight className="crumb" />
            <b>{page}</b>
            <button
              className="search"
              aria-label="Search workspace"
              onClick={() => open("Search")}
            >
              <Search />
              <span>Search workspace...</span>
              <kbd>Ctrl K</kbd>
            </button>
            <button
              className="bare"
              aria-label="Recent activity"
              onClick={() => open("Recent activity")}
            >
              <Bell />
              {running && <i className="dot" />}
            </button>
            <button
              className="avatar user"
              title="Workspace settings"
              onClick={() => go("Settings")}
            >
              CS
            </button>
          </header>
          <main>
            <div className="row title">
              <div>
                <h1>{source?.name ?? detail?.name ?? page}</h1>
                <p>
                  {source
                    ? (source.sample
                        ? "Sample repository"
                        : source.github
                          ? "GitHub · " + viewedRevision?.slice(0, 8)
                          : "Local repository") + " · Source code"
                    : detail
                      ? "Audit " +
                        detail.id +
                        " · " +
                        (detail.revision
                          ? "GitHub · " + detail.revision.slice(0, 8)
                          : detail.project === "sample"
                            ? "Sample repository"
                            : "Local repository")
                      : descriptions[page]}
                </p>
              </div>
              {page === "Settings" ? (
                <button
                  className="primary"
                  disabled={
                    busy ||
                    !draft.model ||
                    (!!draft.secondary && !draft.secondary.model)
                  }
                  onClick={save}
                >
                  <Check />
                  Save changes
                </button>
              ) : source ? (
                <div className="inline wrap">
                  <ExportButton project={source} />
                  <button
                    className="primary"
                    onClick={() => newAudit(source.id)}
                  >
                    <Plus />
                    New audit
                  </button>
                </div>
              ) : page === "Repositories" ? (
                <div className="inline wrap">
                  <PullReview />
                  <button
                    className="primary"
                    onClick={() => open("Import repository")}
                  >
                    <Plus />
                    Import repository
                  </button>
                </div>
              ) : page === "Agents" ? (
                <button onClick={() => go("Settings")}>
                  <SlidersHorizontal />
                  Defaults
                </button>
              ) : page === "Benchmarks" ? (
                <button
                  className="primary"
                  onClick={() => open("Run benchmark")}
                >
                  <Play />
                  Run benchmark
                </button>
              ) : (
                <button
                  className="primary"
                  onClick={() => newAudit(detail?.project)}
                >
                  <Plus />
                  New audit
                </button>
              )}
            </div>
            {error && !modal && <p className="warning">{error}</p>}
            {source ? (
              <Source key={source.id} project={source} route={route} />
            ) : detail?.brief ? (
              <p>Loading audit evidence…</p>
            ) : detail ? (
              <AuditView
                key={route}
                focus={route.split("/finding/")[1]}
                run={detail}
                action={action}
              />
            ) : page === "Overview" ? (
              <>
                <div className="stats">
                  {stats.map(([label, num, I, color, target]) => (
                    <button
                      className="card stat"
                      key={label}
                      onClick={() =>
                        go(
                          label === "Verified"
                            ? "Findings/Verified"
                            : label === "Latest findings"
                              ? "Findings/Latest"
                              : target,
                        )
                      }
                    >
                      <div>
                        <span>{label}</span>
                        <b>{num}</b>
                      </div>
                      <Icon icon={I} color={color} />
                    </button>
                  ))}
                </div>
                <div className="middle">
                  <section className="card hero">
                    <Art />
                    <div className="heroContent">
                      <div className="eyebrow">
                        <Sparkles />
                        Agent runtime
                      </div>
                      <h2>{pretty(settings.model)}</h2>
                      <div className="inline">
                        <span>
                          {settings.provider === "claude_cli"
                            ? "Claude Code CLI"
                            : paid(settings.provider)
                              ? "API"
                              : "Codex CLI"}
                        </span>
                        <i />{" "}
                        <span className="cap">
                          {settings.provider === "chatgpt"
                            ? settings.effort + " effort"
                            : providerNames[settings.provider]}
                        </span>
                        <i />
                        {enabled} agents
                      </div>
                      <button onClick={() => go("Agents")}>
                        <SlidersHorizontal />
                        Configure agents
                        <ArrowUpRight />
                      </button>
                    </div>
                  </section>
                  <Severity items={findings} />
                </div>
                {table(runs.slice(0, 5), "Recent audits", true)}
              </>
            ) : page === "Repositories" ? (
              <div className="grid">
                {projects.map((p) => (
                  <section className="card pad stack" key={p.id}>
                    <div className="inline">
                      <Icon icon={FolderGit2} color="blue" />
                      <a href={"#Repositories/" + p.id} className="repo-title">
                        {p.name}
                      </a>
                      {p.sample && <span className="tag">Sample</span>}
                      {p.github && (
                        <span className="tag">
                          GitHub · {p.revision?.slice(0, 8)}
                        </span>
                      )}
                    </div>
                    <code title={p.path}>
                      {p.sample ? "benchmarks/" + p.name : p.path}
                    </code>
                    <small>
                      {runs.filter((r) => r.project === p.id).length} audits ·{" "}
                      {p.imported || 0} imported advisories{" "}
                      {p.pendingLocal
                        ? " · Recovery needed"
                        : p.head
                          ? " · Approved working copy"
                          : p.backup
                            ? " · Applied locally · Backup saved"
                            : ""}
                    </small>
                    <div className="row wrap project-actions">
                      <a className="btn" href={"#Repositories/" + p.id}>
                        <Code2 />
                        View code
                      </a>
                      <ExportButton project={p} />
                      <SavedTests project={p.id} />
                      <label className="btn">
                        <Upload />
                        Trivy JSON
                        <input
                          type="file"
                          hidden
                          accept=".json"
                          onChange={(e) => {
                            const file = e.target.files?.[0];
                            if (file)
                              run(async () => {
                                if (file.size > 1900000)
                                  throw Error("Choose a report below 1.9 MB.");
                                await api(
                                  "projects/" + p.id + "/trivy",
                                  JSON.parse(await file.text()),
                                );
                                notify("Advisories attached for future audits");
                              });
                          }}
                        />
                      </label>
                      <button onClick={() => newAudit(p.id)}>
                        New audit
                        <ArrowRight />
                      </button>
                    </div>
                  </section>
                ))}
              </div>
            ) : page === "Audits" ? (
              <>
                {table(
                  runs.slice(pageNumber * 15, (pageNumber + 1) * 15),
                  "Audit history",
                )}
                {historyPage("Audits")}
              </>
            ) : page === "Findings" ? (
              route.startsWith("Findings/") ? (
                <>
                  <div className="row">
                    <small>
                      Latest finished audit per repository ·{" "}
                      {route.endsWith("Verified")
                        ? "Verified only"
                        : "Includes deferred decisions"}
                    </small>
                    <button onClick={() => go("Findings")}>Full history</button>
                  </div>
                  <Findings
                    runs={latest.map((r) => ({
                      ...r,
                      findings: (route.endsWith("Verified")
                        ? active(r)
                        : r.findings.filter(
                            (f) => !["Fixed", "Rejected"].includes(f.status),
                          )
                      ).filter(
                        (f) =>
                          !route.endsWith("Verified") ||
                          f.status === "Verified",
                      ),
                    }))}
                  />
                </>
              ) : (
                <>
                  <div className="row">
                    <small>
                      Full history · Includes past audits and fix reviews
                    </small>
                    <button onClick={() => go("Findings/Latest")}>
                      Show latest findings
                    </button>
                  </div>
                  {historyPage("History")}
                  <Findings
                    runs={runs.slice(pageNumber * 15, (pageNumber + 1) * 15)}
                  />
                </>
              )
            ) : page === "Agents" ? (
              <>
                <section className="card row pad wrap">
                  <div className="inline">
                    <Icon icon={Cpu} />
                    <div>
                      <h3>
                        {pretty(settings.model)} ·{" "}
                        {settings.provider === "chatgpt"
                          ? settings.effort
                          : providerNames[settings.provider]}
                      </h3>
                      <small>
                        {!health
                          ? "Checking provider…"
                          : available
                            ? providerNames[settings.provider] +
                              " connected · Model listed"
                            : "Model unavailable · Check Settings"}
                      </small>
                    </div>
                  </div>
                  <button onClick={() => go("Settings")}>
                    Change default
                    <ArrowRight />
                  </button>
                </section>
                <div className="grid">
                  {Object.entries(profiles).map(([role, p]) => (
                    <button
                      className="card pad role"
                      key={role}
                      onClick={() => agent(role)}
                    >
                      <div className="inline">
                        <Icon icon={roles[role][0]} color={roles[role][1]} />
                        <h3>{role}</h3>
                        <Settings2 />
                      </div>
                      <p>{roles[role][2]}</p>
                      <small>
                        {p.enabled
                          ? pretty(p.model || settings.model) +
                            " · " +
                            (settings.provider === "chatgpt"
                              ? (p.effort || settings.effort) + " effort"
                              : providerNames[settings.provider])
                          : "Disabled"}
                      </small>
                    </button>
                  ))}
                </div>
              </>
            ) : page === "Settings" ? (
              <>
                <ConnectionPanel
                  saved={settings}
                  draft={draft}
                  health={health}
                  edit={edit}
                  refresh={() => ping((v) => v + 1)}
                >
                  {fields()}
                </ConnectionPanel>
                <Activity version={data.settingsVersion} />
                <Storage />
                <CliVersions refresh={() => ping((v) => v + 1)} />
                <SecondReviewer
                  saved={settings}
                  draft={draft}
                  edit={edit}
                  recheck={recheck}
                  refresh={() => ping((v) => v + 1)}
                />
                <section className="card pad stack">
                  <div className="row wrap">
                    <h3>Docker runners</h3>
                    <button onClick={() => ping((v) => v + 1)}>
                      Recheck Docker
                    </button>
                    {health?.dockerTarget && (
                      <small>{health.dockerTarget}</small>
                    )}
                  </div>
                  <small role="status">
                    {health?.dockerStatus ?? "Checking Docker…"}
                  </small>
                  {health?.dockerConnected && (
                    <div className="row wrap">
                      <small>
                        pytest · {health.docker ? "Ready" : "Missing image"}
                      </small>
                      <small>
                        Java · {health.javaDocker ? "Ready" : "Missing image"}
                      </small>
                      <small>
                        JS, TS and Node ·{" "}
                        {health.webDocker ? "Ready" : "Missing image"}
                      </small>
                    </div>
                  )}
                  <details className="scope-panel">
                    <summary>Set up and test all three runners</summary>
                    <p>
                      Start a local Linux engine in Docker Desktop or your
                      chosen WSL distribution. From the CyberShell folder with
                      its Python environment active, run
                    </p>
                    <code>python -m cybershell.setup_runners</code>
                    <p>
                      This downloads build dependencies, builds the images and
                      runs three small examples. Recheck Docker when the tests
                      finish.
                    </p>
                  </details>
                </section>
                <section className="card pad stack">
                  <h3>Execution budgets</h3>
                  <div className="grid">
                    {(
                      [
                        ["calls", "Agent attempts per audit", 1, 24],
                        ["parallel", "Concurrent agents", 1, 4],
                        ["timeout", "Timeout per task (seconds)", 15, 600],
                        ["retries", "Retries per task", 0, 2],
                      ] as const
                    ).map(([k, label, min, max]) => (
                      <label key={k}>
                        {label}
                        <input
                          type="number"
                          min={min}
                          max={max}
                          value={draft[k]}
                          onChange={(e) =>
                            edit({ ...draft, [k]: Number(e.target.value) })
                          }
                        />
                        <small>
                          {min} – {max}
                        </small>
                      </label>
                    ))}
                  </div>
                  <small>
                    Retries count toward your attempt limit. Token counts are
                    measured after each response.
                  </small>
                </section>
              </>
            ) : page === "Usage" ? (
              <>
                <UsageModels
                  health={health}
                  connection={settings}
                  secondary={settings.secondary}
                  recheck={recheck}
                  refresh={() => ping((v) => v + 1)}
                  settings={() => go("Settings")}
                />
                <section className="card table">
                  <div className="row">
                    <h3>Audit consumption</h3>
                  </div>
                  <div className="scroll">
                    <table>
                      <thead>
                        <tr>
                          {[
                            "Repository",
                            "Mode",
                            "Attempts",
                            "Model",
                            "Tokens",
                            "Time",
                          ].map((h) => (
                            <th key={h}>{h}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {runs.map((r) => (
                          <tr key={r.id} onClick={() => go(r.id)}>
                            <td>{r.name}</td>
                            <td>{r.mode}</td>
                            <td>
                              {r.calls} /{" "}
                              {r.mode === "Quick" ? 0 : r.settings.calls}
                            </td>
                            <td>
                              {[
                                ...new Set(
                                  r.usage.map(
                                    (u) =>
                                      u.model +
                                      (!u.reportedModel
                                        ? " · unverified"
                                        : u.reportedModel === u.model
                                          ? " · matched"
                                          : " → " +
                                            u.reportedModel +
                                            " (catalog alias)"),
                                  ),
                                ),
                              ].join(", ") || "—"}
                            </td>
                            <td>{tokens(r)}</td>
                            <td>{duration(r)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="pad">
                    Tokens include reported input and output. A dash means no
                    measurement. No billing estimate is inferred.
                  </p>
                </section>
              </>
            ) : (
              <>
                <section className="card table">
                  <div className="row">
                    <h3>Orbit API · exact line matching</h3>
                    <span className="tag">5 labels</span>
                  </div>
                  <div className="scroll">
                    <table>
                      <thead>
                        <tr>
                          {[
                            "Approach",
                            "Source",
                            "Precision",
                            "Recall",
                            "FP rate",
                            "Time",
                            "Attempts",
                            "Tokens",
                          ].map((h) => (
                            <th key={h}>{h}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {[
                          ...runs.filter(
                            (r) => r.benchmark && r.state === "Completed",
                          ),
                          ...comparison,
                        ].map((r, i) => (
                          <tr
                            key={i}
                            onClick={() =>
                              r.id ? go(r.id) : open("Recorded " + r.mode)
                            }
                          >
                            <td>
                              {r.mode === "Solo"
                                ? "Luna alone"
                                : r.mode === "Quick"
                                  ? "Local checks"
                                  : "Multi-agent"}
                            </td>
                            <td>{r.id ? "Your run" : "Recorded"}</td>
                            <td>{pct(r.metrics.precision)}</td>
                            <td>{pct(r.metrics.recall)}</td>
                            <td>{pct(r.metrics.falsePositive)}</td>
                            <td>{duration(r)}</td>
                            <td>{r.calls}</td>
                            <td>{tokens(r)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="pad">
                    Recorded runs used the bundled sample. Each non-rejected
                    file and line pair counts once. A nearby line is a miss,
                    even when the description is correct. The false-positive
                    denominator includes all unlabeled lines. This small fixture
                    does not establish general accuracy.
                  </p>
                </section>
              </>
            )}
          </main>
        </div>
        {modal && (
          <Modal title={modal} close={() => open("")}>
            {modal === "New audit" ? (
              <>
                <label>
                  Repository
                  <select
                    value={project}
                    onChange={(e) => {
                      choose(e.target.value);
                      agree(false);
                    }}
                  >
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                        {p.sample ? " · Sample" : ""}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  className="link"
                  onClick={() => open("Import repository")}
                >
                  <Plus />
                  Import repository
                </button>
                <label>Audit mode</label>
                <div className="modes">
                  {["Quick", "Standard", "Deep"].map((m) => (
                    <button
                      key={m}
                      className={m === mode ? "selected" : ""}
                      onClick={() => {
                        select(m);
                        allowGenerated(false);
                        agree(false);
                      }}
                    >
                      {m}
                    </button>
                  ))}
                </div>
                <small>
                  {mode === "Quick"
                    ? "Local checks only. No model calls."
                    : mode === "Deep"
                      ? "Specialist review, verification and eligible patch proposals."
                      : "Targeted specialists and an independent evidence review."}
                </small>
                {mode !== "Quick" && (
                  <label>
                    Maximum model attempts
                    <input
                      type="number"
                      min={1}
                      max={24}
                      value={budget}
                      onChange={(e) => limit(Number(e.target.value))}
                    />
                    <small>
                      {providerNames[settings.provider]} ·{" "}
                      {pretty(settings.model)} by default · Role overrides apply{" "}
                      {settings.secondary &&
                        " · Allow at least 3 attempts for two reviewers."}
                    </small>
                  </label>
                )}
                <label className="check">
                  <input
                    type="checkbox"
                    disabled={javaCheck || webCheck !== "off"}
                    checked={incremental}
                    onChange={(e) => inc(e.target.checked)}
                  />
                  Analyze only changed files when a baseline exists
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    disabled={!health?.docker || scope?.maskedPython}
                    checked={tests}
                    onChange={(e) => {
                      test(e.target.checked);
                      allowGenerated(false);
                      setSaved([]);
                      agree(false);
                    }}
                  />
                  Run pytest in Docker{" "}
                  {health?.docker || !health?.dockerConnected
                    ? ""
                    : "· Image unavailable"}
                </label>
                {scope?.maskedPython && (
                  <small>
                    Pytest is unavailable because a Python file contains masked
                    lines. Choose a scope without masked Python files to run it.
                  </small>
                )}
                {tests && mode !== "Quick" && (
                  <div className="scope-panel generated-approval">
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={generatedTests}
                        onChange={(e) => {
                          allowGenerated(e.target.checked);
                          agree(false);
                        }}
                      />
                      Also run newly generated tests in Docker
                    </label>
                    <small>
                      {generatedTests
                        ? "Applies to this audit and its fix checks. The model’s pytest code will run before you see it."
                        : "You can inspect generated tests in the report and save them for a later run."}
                    </small>
                  </div>
                )}
                {health?.dockerStatus && !health.dockerConnected && (
                  <small>{health.dockerStatus}</small>
                )}
                {scope && (
                  <ProjectChecks
                    python={tests}
                    scope={scope}
                    saved={savedTests}
                    choose={(ids) => {
                      setSaved(ids);
                      agree(false);
                    }}
                    java={javaCheck}
                    setJava={(v) => {
                      setJava(v);
                      agree(false);
                      if (v) inc(false);
                    }}
                    engineReady={!!health?.dockerConnected}
                    javaReady={!!health?.javaDocker}
                    web={webCheck}
                    setWeb={(v) => {
                      setWeb(v);
                      agree(false);
                      if (v !== "off") inc(false);
                    }}
                    ready={!!health?.webDocker}
                  />
                )}
                {scope ? (
                  <details className="scope-panel">
                    <summary>
                      {scope.paths.length} eligible files · {scope.policy} ·
                      Review scope
                    </summary>
                    <p>
                      {scope.excluded} filtered within the folders visited. Git
                      and CyberShell ignore rules apply.
                    </p>
                    {mode !== "Quick" && (
                      <p>
                        {destination(settings)} may receive paths, masked
                        excerpts and findings
                        {tests || javaCheck || webCheck !== "off"
                          ? " with test results"
                          : ""}
                        .{" "}
                        {settings.secondary &&
                          "The second reviewer at " +
                            destination(settings.secondary) +
                            " may receive the same verification evidence."}{" "}
                        Each call uses a subset selected during the audit.
                      </p>
                    )}
                    {tests && (
                      <p>
                        Docker receives eligible Python files and selected saved
                        tests
                        {generatedTests && mode !== "Quick"
                          ? ", plus newly generated tests"
                          : ""}
                        , including on incremental runs.
                      </p>
                    )}
                    <ScopeFiles key={scope.scope} scope={scope} />
                  </details>
                ) : scopeError ? (
                  <p className="warning">{scopeError}</p>
                ) : (
                  <small>Checking eligible files…</small>
                )}
                {mode !== "Quick" && (
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={consent}
                      onChange={(e) => agree(e.target.checked)}
                    />
                    I authorize sending selected code from {current?.name}
                    {current?.revision
                      ? " (" + current.revision.slice(0, 8) + ")"
                      : ""}{" "}
                    to {destination(settings)}
                    {settings.secondary &&
                      " and the secondary reviewer " +
                        destination(settings.secondary)}
                    .
                  </label>
                )}
                <button
                  className="primary"
                  disabled={
                    busy ||
                    !!running ||
                    !current ||
                    !scope ||
                    (tests && scope.maskedPython) ||
                    (mode !== "Quick" &&
                      (!consent || (!!settings.secondary && budget < 3)))
                  }
                  onClick={() => start()}
                >
                  <Play />
                  {running ? "Audit in progress" : "Start audit"}
                </button>
              </>
            ) : modal === "Import repository" ? (
              <>
                <div className="modes import-tabs">
                  <button
                    disabled={busy}
                    aria-pressed={!github}
                    onClick={() => {
                      if (github) {
                        remote(false);
                        setPath("");
                        agree(false);
                      }
                    }}
                  >
                    <FolderGit2 />
                    Local folder
                  </button>
                  <button
                    disabled={busy}
                    aria-pressed={github}
                    onClick={() => {
                      if (!github) {
                        remote(true);
                        setPath("");
                        agree(false);
                      }
                    }}
                  >
                    <Cloud />
                    GitHub URL
                  </button>
                </div>
                <label>
                  {github ? "Public repository URL" : "Absolute folder path"}
                  <input
                    autoFocus
                    disabled={busy}
                    type={github ? "url" : "text"}
                    key={String(github)}
                    placeholder={
                      github
                        ? "https://github.com/owner/repository"
                        : "C:\\Projects\\my-app"
                    }
                    value={path}
                    onChange={(e) => {
                      setPath(e.target.value);
                      agree(false);
                    }}
                  />
                </label>
                <small>
                  {github
                    ? "Import the latest default-branch snapshot. Reimport the URL to update it. Public projects only, up to 16 MiB compressed. For private repositories, use a local checkout."
                    : "Paste the full path of a folder on this computer. CyberShell saves the path and reads the current files on each audit."}
                </small>
                {!github && (
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={includeUntracked}
                      onChange={(e) => {
                        setExtras(e.target.checked);
                        agree(false);
                      }}
                    />
                    Include untracked Git files. Git defaults to tracked files
                    only. Both ignore files still apply.
                  </label>
                )}
                <small>
                  Use .gitignore or .cybershellignore to exclude files from
                  audits and ZIP exports.
                </small>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={consent}
                    onChange={(e) => agree(e.target.checked)}
                  />
                  I have permission to review this{" "}
                  {github ? "repository" : "folder"}.
                </label>
                <button
                  disabled={!path || !consent || busy}
                  className="primary"
                  onClick={() =>
                    run(async () => {
                      const p = await api<{ id: string }>(
                        github ? "projects/github" : "projects",
                        {
                          ...(github
                            ? { url: path }
                            : { path, includeUntracked }),
                          authorized: true,
                        },
                      );
                      setPath("");
                      notify(
                        "Repository connected. Choose an audit or close to browse the code.",
                      );
                      go("Repositories/" + p.id);
                      newAudit(p.id);
                    })
                  }
                >
                  {busy ? "Importing…" : "Import and configure"}
                  <ArrowRight />
                </button>
              </>
            ) : modal === "Search" ? (
              <>
                <input
                  autoFocus
                  value={q}
                  onChange={(e) => search(e.target.value)}
                  placeholder="Find a page, repository or audit…"
                />
                {[
                  ...Object.keys(nav).map((n) => [n, n]),
                  ...projects.map((p) => [p.name, "Repositories/" + p.id]),
                  ...runs.map((r) => [
                    r.name + " · " + r.mode + " · " + date(r.started),
                    r.id,
                  ]),
                ]
                  .filter(([n]) => n.toLowerCase().includes(q.toLowerCase()))
                  .slice(0, 12)
                  .map(([label, id]) => (
                    <button
                      key={label + id}
                      className="result"
                      onClick={() => go(id)}
                    >
                      {label}
                      <ChevronRight />
                    </button>
                  ))}
              </>
            ) : modal === "Recent activity" ? (
              runs
                .flatMap((r) => r.events.map((e) => ({ ...e, r })))
                .sort((a, b) => b.at - a.at)
                .slice(0, 12)
                .map((e, i) => (
                  <button key={i} className="result" onClick={() => go(e.r.id)}>
                    {e.r.name} · {e.message}
                    <small>{date(e.at)}</small>
                  </button>
                ))
            ) : modal === "Quick guide" ? (
              <>
                <p>
                  Import a GitHub URL or local folder from Repositories or use
                  the included orbit-api sample. The first sample audit runs
                  locally when the server starts.
                </p>
                <p>
                  Quick runs local checks. Standard adds AI specialists. Deep
                  can suggest patches for verified QA issues. Inspect the audit
                  to export a report or approve a proposed diff.
                </p>
                <p>
                  Open a finding and select Fix it now to request a reviewed
                  change. Approve the diff in Patches. For a local folder,
                  choose Apply to original repository to review and write the
                  files. Roll back the last write in Repositories. Export lets
                  you download the working copy or publish a GitHub branch.
                </p>
                <p>
                  Settings lets you choose models, enter API keys and enable a
                  second opinion. Only share code with authorized providers.
                </p>
                <button onClick={() => go("Settings")}>
                  Open settings
                  <ArrowRight />
                </button>
              </>
            ) : modal === "Run benchmark" ? (
              <>
                <p>
                  Run one approach on the bundled sample with fixed settings.
                  Both agent modes use GPT-6 Luna at low effort through your
                  ChatGPT subscription, even when a local provider is selected.
                </p>
                {["Quick", "Solo", "Standard"].map((m) => (
                  <button
                    key={m}
                    disabled={busy || !!running}
                    onClick={() => start(m)}
                  >
                    {m} ·{" "}
                    {m === "Quick"
                      ? "Local only"
                      : m === "Solo"
                        ? "Authorize 1 Codex call"
                        : "Authorize up to 7 calls"}
                  </button>
                ))}
              </>
            ) : modal.startsWith("Recorded ") ? (
              comparison
                .find((r) => "Recorded " + r.mode === modal)
                ?.findings.map((f) => (
                  <div key={f.id}>
                    {f.title}
                    <small>
                      {f.path}:{f.line} · {f.status}
                    </small>
                  </div>
                ))
            ) : (
              roles[modal] && (
                <>
                  {fields(modal)}
                  <button className="primary" disabled={busy} onClick={save}>
                    Save agent
                  </button>
                </>
              )
            )}
            {error && <p className="warning">{error}</p>}
          </Modal>
        )}
        {notice && (
          <div className="toast">
            <CircleCheck />
            {notice}
          </div>
        )}
      </div>
    </Workspace.Provider>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
