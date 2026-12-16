import {
  PullReview,
  ThresholdChoice,
  ProjectChecks,
  SavedTests,
  ScopeFiles,
} from "./ReviewTools";
import { ModelFields, UsageModels, listed } from "./ModelFields";
import { Workspace, ExportButton } from "./Actions";
import { ApiError, paid, sameSource } from "./api";
import { ModelDestinations } from "./ModelDestinations";
import { Activity } from "./Activity";
import { CliVersions } from "./CliVersions";
import { ConnectionPanel, SecondReviewer } from "./ConnectionPanel";
import { providerNames } from "./api";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowRight,
  Network,
  Moon,
  Sun,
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
  History,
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
  Terminal,
  Upload,
  X,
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
  type State,
  type Settings,
  type Run,
  type Health,
} from "./api";
import { Benchmarks } from "./Benchmarks";
import { Overview, type Stat } from "./Overview";
import "./palette.css";
import { Storage } from "./Storage";
import "./styles.css";
import { QuickGuide } from "./QuickGuide";
import { useServer } from "./useServer";
import "./source.css";
import { RepositoryGraph } from "./RepositoryGraph";
import { Source } from "./Source";
import { roles, Badge, Icon, Modal, Severity } from "./components";
import { UsageSummary } from "./UsageSummary";
import { Attention, pending, type StreamStatus } from "./Monitor";
import { Findings, AuditView } from "./AuditView";
import { FindingCard } from "./FindingCard";
import "./workspace.css";
import "./sections.css";
import { WorkspaceChat } from "./WorkspaceChat";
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
  Findings: "Review active findings from the latest audit of each repository.",
  Agents: "Customize the instructions and model for each role.",
  Settings: "Connect models and set execution limits for future audits.",
  Benchmarks: "Compare detection accuracy and usage on the same sample code.",
  Usage: "Track measured model usage and execution budgets.",
};
function preference(key: string) {
  try {
    return localStorage.getItem("cybershell." + key);
  } catch {
    return null;
  }
}
function findingRoute(view: string) {
  return /^Findings\/([a-f0-9]{12})\/([a-f0-9]+)$/.exec(view);
}
function App() {
  const [dark, setDark] = useState(() => preference("theme") !== "light");
  const [docked, setDocked] = useState(() => preference("sidebar") === "true");
  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = dark ? "dark" : "light";
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute(
        "content",
        getComputedStyle(root).getPropertyValue("--page").trim(),
      );
  }, [dark]);
  function changeTheme() {
    setDark(!dark);
    try {
      localStorage.setItem("cybershell.theme", dark ? "light" : "dark");
    } catch {
      /* Keep the choice for this visit if persistence is disabled. */
    }
  }
  useEffect(() => {
    try {
      localStorage.setItem("cybershell.sidebar", String(docked));
    } catch {
      /* Private windows may disallow persistence. */
    }
  }, [docked]);
  const [data, set] = useState<State>(),
    [health, setHealth] = useState<Health>(),
    [benchmarkProject, selectBenchmark] = useState("sample");
  const [route, setRoute] = useState(location.hash.slice(1) || "Overview"),
    [modal, show] = useState(""),
    [error, fail] = useState(""),
    [notice, notify] = useState(""),
    [busy, wait] = useState(false);
  const [collapsed, collapse] = useState(false),
    [mobile, mobileNav] = useState(false),
    [draft, setDraft] = useState<Settings>(),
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
    [authenticated, setAuthenticated] = useState(false),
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
  const [staleDraft, setStaleDraft] = useState(false);
  const baseVersion = useRef("");
  const dirty = useRef(false);
  const editingRoute = useRef(route);
  const edit = (value: Settings) => {
    dirty.current = true;
    setDraft(value);
  };
  const resetDraft = (source: State) => {
    baseVersion.current = source.configVersion;
    editingRoute.current = route;
    dirty.current = false;
    setStaleDraft(false);
    setDraft(structuredClone(source.settings));
  };
  const [loadError, setLoadError] = useState("");
  const refresh = async () => {
    const id = ++requestId.current;
    const view = location.hash.slice(1);
    const parameters = new URLSearchParams({ compact: "true" });
    if (/^[a-f0-9]{12}$/.test(view.split("/")[0]))
      parameters.set("focus", view.split("/")[0]);
    const audit = new URLSearchParams(view.split("?")[1]).get("audit");
    if (
      view.startsWith("Repositories/") &&
      audit &&
      /^[a-f0-9]{12}$/.test(audit)
    )
      parameters.set("focus", audit);
    const target = findingRoute(view);
    if (target) parameters.set("focus", target[1]);
    if (view.startsWith("History/"))
      parameters.set(
        "history",
        String(Math.max(0, parseInt(view.split("/")[1]) || 0)),
      );
    try {
      const next = await api<State>(
        "state?" + parameters,
        undefined,
        AbortSignal.timeout(15000),
      );
      if (id === requestId.current) {
        set(next);
        setLoadError("");
      }
    } catch (e) {
      if (id === requestId.current) setLoadError((e as Error).message);
    }
  };
  const { offline, retry } = useServer(refresh, !!data);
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
  const menuToggle = useRef<HTMLButtonElement>(null);
  const menuClose = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => {
    if (!mobile) return;
    const narrow = matchMedia("(max-width: 800px)");
    const close = () => mobileNav(false);
    const trigger = menuToggle.current;
    menuClose.current?.focus({ preventScroll: true });
    narrow.addEventListener("change", close);
    return () => {
      narrow.removeEventListener("change", close);
      trigger?.focus({ preventScroll: true });
    };
  }, [mobile]);
  const open = (name: string) => {
    mobileNav(false);
    fail("");
    if (name === "Import repository") {
      remote(false);
      setAuthenticated(false);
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

    const hash = () => {
      const next = location.hash.slice(1) || "Overview";
      mobileNav(false);
      setRoute(next);
      if (
        next === "Findings" ||
        next.startsWith("Repositories/") ||
        findingRoute(next) ||
        next.startsWith("History/") ||
        /^[a-f0-9]{12}$/.test(next.split("/")[0])
      )
        refresh();
      window.scrollTo(0, 0);
    };
    const keys = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        if (!document.querySelector("dialog[open]")) open("Search");
      }
      if (e.key === "Escape" && !document.querySelector("dialog[open]")) {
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
  const [streamStatus, setStreamStatus] = useState<StreamStatus>("Connecting");
  useEffect(() => {
    if (!running) return;
    setStreamStatus("Connecting");
    let stream: EventSource;
    let retry: number | undefined;
    const connect = () => {
      stream = new EventSource("/api/audits/" + running + "/events");
      stream.onmessage = (e) => {
        const r: Run = JSON.parse(e.data);
        setStreamStatus("Live");
        set(
          (old) =>
            old && {
              ...old,
              runs: old.runs.map((a) => (a.id === r.id ? r : a)),
            },
        );
        if (!alive(r)) {
          stream.close();
          refresh();
        }
      };
      stream.onerror = () => {
        setStreamStatus("Reconnecting");
        // EventSource retries transient errors itself. A closed source needs a new connection.
        if (stream.readyState === EventSource.CLOSED) {
          retry = window.setTimeout(() => {
            refresh();
            connect();
          }, 3000);
        }
      };
    };
    connect();
    return () => {
      window.clearTimeout(retry);
      stream.close();
    };
  }, [running]);
  useEffect(() => {
    if (!data) return;
    if (
      dirty.current &&
      editingRoute.current === route &&
      data.configVersion !== baseVersion.current
    ) {
      setStaleDraft(true);
      return;
    }
    resetDraft(data);
  }, [route, !!data, data?.configVersion]);
  useEffect(() => {
    if (recheck) refresh();
  }, [recheck]);
  if (!data || !draft)
    return (
      <div className="splash">
        <img width="42" src="/mark.svg" />
        {loadError ? (
          <div role="alert" className="startup-error">
            <strong>Couldn’t open your workspace</strong>
            <p>Check that CyberShell is running, then try again.</p>
            <small>{loadError}</small>
            <button
              onClick={() => {
                setLoadError("");
                refresh();
              }}
            >
              Retry connection
            </button>
          </div>
        ) : (
          "Opening CyberShell…"
        )}
      </div>
    );
  const { runs, projects, settings } = data,
    profiles = settings.profiles;
  const detail = runs.find((r) => r.id === route.split("/")[0]);
  const target = findingRoute(route);
  const selectedRun = target ? runs.find((r) => r.id === target[1]) : undefined;
  const selectedFinding = selectedRun?.findings.find(
    (f) => f.id === target?.[2],
  );
  const source = projects.find(
    (p) => route.split("?")[0] === "Repositories/" + p.id,
  );
  const graphMode =
    new URLSearchParams(route.split("?")[1]).get("view") === "graph";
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
      : route.startsWith("Benchmarks/")
        ? "Benchmarks"
        : route.startsWith("Audits/")
          ? "Audits"
          : route.startsWith("Findings/") || route.startsWith("History/")
            ? "Findings"
            : Object.hasOwn(nav, route)
              ? route
              : "Overview";
  const PageIcon = nav[page];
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
  const outdated = latest.filter((r) => {
    const project = projects.find((p) => p.id === r.project);
    return project && !sameSource(project, r);
  });
  const enabled = Object.values(profiles).filter((p) => p.enabled).length;
  const current = projects.find((p) => p.id === project);
  const newAudit = (id?: string, mode: "Quick" | "Standard" = "Standard") => {
    choose(id || projects[0]?.id);
    limit(settings.calls);
    inc(false);
    test(false);
    select(mode);
    open("New audit");
  };
  const agent = (role: string) => {
    resetDraft(data);
    open(role);
  };
  const run = async (fn: () => Promise<void>) => {
    wait(true);
    fail("");
    try {
      await fn();
      await refresh();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) await refresh();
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
          ? {
              project: benchmarkProject,
              mode: bench,
              benchmark: true,
              settingsVersion: data.benchmarkVersion,
              consent: bench !== "Quick",
            }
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
      await api("settings", { ...draft, configVersion: baseVersion.current });
      dirty.current = false;
      open("");
      notify("Settings saved for future audits");
    });
  const conflict = staleDraft && (
    <div className="warning reconnect" role="alert">
      <span>
        Settings changed in another tab. Your unsaved changes are still shown.
        Reloading will discard them.
      </span>
      <button
        onClick={() => {
          resetDraft(data);
          fail("");
        }}
      >
        Reload saved settings
      </button>
    </div>
  );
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
                    ? "History/0"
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
        <h2 className="section-title">{title}</h2>
        {short && (
          <button className="link" onClick={() => go("Audits")}>
            View all <ArrowRight />
          </button>
        )}
      </div>
      {!list.length ? (
        <div className="audit-empty">
          <Radar aria-hidden="true" />
          <strong>
            {runs.length ? "No audits on this page" : "No audits yet"}
          </strong>
          {runs.length ? (
            <button className="link" onClick={() => go("Audits")}>
              Back to recent audits
            </button>
          ) : (
            <>
              <p>
                Run a Quick audit on a sample repository to see findings here.
              </p>
              <button onClick={() => go("Repositories")}>
                Browse repositories <ArrowRight />
              </button>
            </>
          )}
        </div>
      ) : (
        <div className="scroll audit-list">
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
                  <th key={v} scope="col">
                    {v || <span className="sr-only">Open audit</span>}
                  </th>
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
                  <td data-label="Mode">{r.mode}</td>
                  <td>
                    <Badge>{r.state}</Badge>
                  </td>
                  <td data-label="Findings">
                    {r.openCount ?? active(r).length}
                  </td>
                  <td data-label="Duration">{duration(r)}</td>
                  <td data-label="Started">{date(r.started)}</td>
                  <td>
                    <ChevronRight />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
  const menu = (items: string[]) =>
    items.map((name) => {
      const I = nav[name];
      return (
        <button
          key={name}
          title={name}
          aria-current={page === name ? "page" : undefined}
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
  const stats: Stat[] = [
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
        data-section={page === "Overview" ? undefined : page}
        className={
          "app " +
          (docked ? "docked " : "") +
          (collapsed ? "compact " : "") +
          (mobile ? "mobile" : "")
        }
      >
        {mobile && <div className="veil" onClick={() => mobileNav(false)} />}
        <div className="workspace-bar">
          <aside id="workspace-nav" aria-label="Workspace navigation">
            {mobile && (
              <button
                className="bare close-drawer"
                aria-label="Close navigation"
                ref={menuClose}
                onClick={() => mobileNav(false)}
              >
                <X />
              </button>
            )}
            <a
              className="brand"
              aria-label="CyberShell overview"
              href="#Overview"
              onClick={() => mobileNav(false)}
            >
              <img src="/mark.svg" alt="" />
              <span title={"CyberShell " + data.version}>CyberShell</span>
            </a>
            <nav aria-label="Workspace" className="sections">
              <small>Workspace</small>
              {menu(["Overview", "Repositories", "Audits", "Findings"])}
              <small>Intelligence</small>
              {menu(["Agents", "Benchmarks", "Usage"])}
            </nav>
            <nav className="bottom" aria-label="Preferences">
              {menu(["Settings"])}
              <button title="Help" onClick={() => open("Quick guide")}>
                <CircleHelp />
                <span>Help &amp; guide</span>
              </button>
            </nav>
            <button
              className="account"
              title={
                offline
                  ? "Local workspace · Server offline"
                  : "Local workspace · Server online"
              }
              onClick={() => go("Settings")}
            >
              <span className="initials" aria-hidden="true">
                CS
                <i className={offline ? "dot disconnected" : "dot"} />
              </span>
              <span className="avatar">
                <Terminal />
              </span>
              <span>
                <strong>Local workspace</strong>
                <small>
                  <i className={offline ? "dot disconnected" : "dot"} />
                  {offline ? "Server offline" : "Server online"}
                </small>
              </span>
              <ChevronDown />
            </button>
          </aside>
          <header inert={mobile}>
            <button
              className="bare panel"
              ref={menuToggle}
              aria-controls="workspace-nav"
              aria-label="Toggle sidebar"
              title="Toggle sidebar"
              onClick={() => {
                if (innerWidth <= 800) mobileNav(!mobile);
                else if (innerWidth < 1120) collapse(!collapsed);
                else {
                  collapse(false);
                  setDocked(!docked);
                }
              }}
            >
              <PanelLeft />
            </button>
            <a className="mobile-brand" href="#Overview">
              <img alt="" src="/mark.svg" />
              CyberShell
            </a>
            <span className="divider" />
            <span className="crumb">Workspace</span>
            <ChevronRight className="crumb" />
            <b>{page}</b>
            <button
              className="search"
              aria-label="Search workspace"
              title="Search workspace · Ctrl K"
              onClick={() => open("Search")}
            >
              <Search />
              <span>Search workspace...</span>
              <kbd>Ctrl K</kbd>
            </button>
            <button
              className="bare"
              aria-label="Recent activity"
              title="Recent activity"
              onClick={() => open("Recent activity")}
            >
              <Bell />
              {(running ||
                runs.some((r) => r.state === "Paused" || pending(r))) && (
                <i className="dot" />
              )}
            </button>
            <button
              className="bare appearance"
              onClick={changeTheme}
              title={dark ? "Use light theme" : "Use dark theme"}
              aria-label={dark ? "Use light theme" : "Use dark theme"}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
            <button
              className="avatar user"
              title="Workspace settings"
              onClick={() => go("Settings")}
            >
              CS
            </button>
            <WorkspaceChat
              key={data.settingsVersion}
              newAudit={newAudit}
              data={data}
              go={go}
              refresh={refresh}
              offline={offline}
            />
          </header>
        </div>
        <div className="shell" inert={mobile}>
          <main>
            {page !== "Overview" && (
              <div className="row title">
                <div className="page-heading">
                  <span className="page-mark" aria-hidden="true">
                    <PageIcon />
                  </span>
                  <h1>{source?.name ?? detail?.name ?? page}</h1>
                  <p>
                    {source
                      ? (source.sample
                          ? "Sample repository"
                          : source.github
                            ? (source.authenticated
                                ? "GitHub CLI · "
                                : "GitHub · ") + viewedRevision?.slice(0, 8)
                            : "Local repository") +
                        (graphMode ? " · Dependency graph" : " · Source code")
                      : detail
                        ? "Audit " +
                          detail.id +
                          " · " +
                          (detail.revision
                            ? "GitHub · " + detail.revision.slice(0, 8)
                            : detail.benchmark ||
                                projects.some(
                                  (p) => p.id === detail.project && p.sample,
                                )
                              ? "Sample repository"
                              : "Local repository")
                        : descriptions[page]}
                  </p>
                </div>
                {page === "Settings" ? (
                  <button
                    className="primary save"
                    disabled={
                      busy ||
                      staleDraft ||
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
                    <PullReview defaultThreshold={settings.blockAt} />
                    <button
                      className="primary import"
                      onClick={() => open("Import repository")}
                    >
                      <Plus />
                      Import repository
                    </button>
                  </div>
                ) : page === "Agents" ? (
                  <button className="auxiliary" onClick={() => go("Settings")}>
                    <SlidersHorizontal />
                    Defaults
                  </button>
                ) : page === "Benchmarks" ? (
                  <button
                    className="primary benchmark"
                    onClick={() => open("Run benchmark")}
                  >
                    <Play />
                    Run benchmark
                  </button>
                ) : (
                  <button
                    className="primary"
                    onClick={() =>
                      newAudit(detail?.project ?? selectedRun?.project)
                    }
                  >
                    <Plus />
                    New audit
                  </button>
                )}
              </div>
            )}
            {(offline || loadError) && (
              <div role="alert" className="warning reconnect">
                <span>
                  {offline
                    ? "Server offline. Showing the last saved view."
                    : "Couldn’t refresh this view. " + loadError}
                </span>
                <button onClick={offline ? retry : refresh}>
                  Retry connection
                </button>
              </div>
            )}
            {error && !modal && !staleDraft && (
              <p className="warning">{error}</p>
            )}
            {!modal && page === "Settings" && conflict}
            {!detail &&
              (page === "Overview" ||
                (page === "Findings" && !route.startsWith("History/"))) &&
              outdated.map((r) => (
                <div
                  className="warning reconnect"
                  key={r.project}
                  role="status"
                >
                  <span>
                    <strong>{r.name}</strong> · Findings reflect an older source
                    version. The current copy hasn’t been checked yet.
                  </span>
                  <button
                    disabled={!!running}
                    onClick={() => {
                      newAudit(r.project);
                      select("Quick");
                    }}
                  >
                    Review Quick audit
                  </button>
                </div>
              ))}
            {source ? (
              graphMode ? (
                <RepositoryGraph
                  key={route}
                  live={streamStatus === "Live"}
                  project={source}
                  runs={runs}
                  route={route}
                  refresh={refresh}
                />
              ) : (
                <Source key={source.id} project={source} route={route} />
              )
            ) : detail?.brief ? (
              <p>Loading audit evidence…</p>
            ) : detail ? (
              <AuditView
                key={route}
                streamStatus={streamStatus}
                openPatches={route.endsWith("/patches")}
                focus={
                  route.endsWith("/first-finding")
                    ? (active(detail)[0]?.id ?? detail.findings[0]?.id)
                    : route.split("/finding/")[1]
                }
                run={detail}
                action={action}
              />
            ) : page === "Overview" ? (
              <>
                <Overview
                  stats={stats}
                  description={descriptions.Overview}
                  offline={offline}
                  settings={settings}
                  enabled={enabled}
                  go={go}
                  start={() => newAudit()}
                  importProject={() => open("Import repository")}
                />
                <div className="overview-grid">
                  <div className="overview-feed">
                    <Attention runs={runs} status={streamStatus} />
                    {table(runs.slice(0, 5), "Recent audits", true)}
                  </div>
                  <Severity items={findings} />
                </div>
              </>
            ) : page === "Repositories" ? (
              <div className="grid repositories">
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
                          {p.authenticated ? "GitHub CLI" : "GitHub"} ·{" "}
                          {p.revision?.slice(0, 8)}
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
                      <a
                        className="btn"
                        href={"#Repositories/" + p.id + "?view=graph"}
                      >
                        <Network />
                        Graph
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
              target ? (
                <>
                  <div className="row wrap">
                    <small>
                      {selectedRun
                        ? selectedRun.name +
                          " · " +
                          selectedRun.mode +
                          " audit · " +
                          date(selectedRun.started)
                        : "Saved finding"}
                    </small>
                    <div className="inline wrap">
                      {selectedRun && (
                        <button onClick={() => go(selectedRun.id)}>
                          Open audit
                        </button>
                      )}
                      <button onClick={() => go("Findings")}>
                        Show latest findings
                      </button>
                    </div>
                  </div>
                  <div className="stack finding-list">
                    {selectedRun?.brief && !selectedFinding ? (
                      <p role="status">Loading finding…</p>
                    ) : selectedRun && selectedFinding ? (
                      <FindingCard
                        key={route}
                        r={selectedRun}
                        f={selectedFinding}
                        expanded
                      />
                    ) : (
                      <p className="warning">
                        This finding is no longer available.
                      </p>
                    )}
                  </div>
                </>
              ) : route.startsWith("History/") ? (
                <>
                  <div className="row wrap">
                    <small>
                      Full history · Includes past audits and fix reviews
                    </small>
                    <button
                      className="auxiliary"
                      onClick={() => go("Findings")}
                    >
                      Show latest findings
                    </button>
                  </div>
                  {historyPage("History")}
                  <Findings
                    key={route}
                    runs={runs.slice(pageNumber * 15, (pageNumber + 1) * 15)}
                    scope="history"
                  />
                </>
              ) : (
                <>
                  <div className="row wrap">
                    <small>Latest finished audit per repository</small>
                    <button
                      className="auxiliary"
                      onClick={() => go("History/0")}
                    >
                      <History aria-hidden="true" />
                      Full history
                    </button>
                  </div>
                  <Findings
                    key={route}
                    runs={latest}
                    scope={
                      route === "Findings/Verified" ? "verified" : "latest"
                    }
                  />
                </>
              )
            ) : page === "Agents" ? (
              <>
                <section className="card row pad wrap agent-default">
                  <div className="inline">
                    <Icon icon={Cpu} />
                    <div>
                      <h2 className="section-title">
                        {pretty(settings.model)} ·{" "}
                        {settings.provider === "chatgpt"
                          ? settings.effort
                          : providerNames[settings.provider]}
                      </h2>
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
                  <button className="auxiliary" onClick={() => go("Settings")}>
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
                <small>CyberShell v{data.version} · MIT license</small>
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
                  <h3>Pull request checks</h3>
                  <ThresholdChoice
                    value={draft.blockAt}
                    onChange={(blockAt) => edit({ ...draft, blockAt })}
                  />
                  <small>
                    Only new findings can block a PR. All findings stay visible.
                    You can override this for a single review. Use{" "}
                    <code>--fail-on</code> for CI.
                  </small>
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
                <UsageSummary runs={runs} />
              </>
            ) : (
              <Benchmarks
                tab={route.split("/")[1]}
                runs={runs}
                onSelect={selectBenchmark}
              />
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
                  Check changed files and affected Python callers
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
                    {!!scope.excluded && scope.exclusions && (
                      <p>
                        {Object.entries(scope.exclusions)
                          .map(([why, count]) => count + " " + why)
                          .join(" · ")}
                      </p>
                    )}
                    {mode !== "Quick" && (
                      <p>
                        Models listed below may receive paths, masked excerpts
                        and findings
                        {tests || javaCheck || webCheck !== "off"
                          ? " with test results"
                          : ""}
                        . Each call uses a subset selected during the audit.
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
                {mode !== "Quick" && current?.authenticated && (
                  <p className="warning">
                    GitHub CLI import. Confirm you can share code from this
                    repository with the selected models. Choose Quick to keep
                    this review local.
                  </p>
                )}
                {mode !== "Quick" && (
                  <ModelDestinations settings={settings} mode={mode} />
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
                    to the models listed above.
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
                        setAuthenticated(false);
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
                  {github
                    ? authenticated
                      ? "Repository URL"
                      : "Public repository URL"
                    : "Absolute folder path"}
                  <input
                    autoFocus
                    data-initial-focus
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
                {github && (
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={authenticated}
                      disabled={busy}
                      onChange={(e) => {
                        setAuthenticated(e.target.checked);
                        agree(false);
                      }}
                    />
                    Use GitHub CLI for private repositories
                  </label>
                )}
                <small>
                  {github
                    ? authenticated
                      ? "Sign in with gh auth login first. Your active GitHub account downloads the default branch and any later ZIP exports. CyberShell stores the filtered snapshot locally. No model runs on import."
                      : "Download the latest public default branch without signing in. Reimport to update it. The compressed limit is 16 MiB."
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
                            ? { url: path, authenticated }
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
                  data-initial-focus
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
              <QuickGuide
                runs={runs}
                go={go}
                configure={() => {
                  mobileNav(false);
                  newAudit("sample");
                  select("Quick");
                }}
              />
            ) : modal === "Run benchmark" ? (
              <>
                <p>
                  Run one approach on the original sample with fixed settings.
                  Both agent modes use GPT-6 Luna at low effort through your
                  ChatGPT subscription, even when a local provider is selected.
                </p>
                <label>
                  Benchmark repository
                  <select
                    value={benchmarkProject}
                    onChange={(e) => selectBenchmark(e.target.value)}
                  >
                    {projects
                      .filter((p) => p.sample)
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name}
                        </option>
                      ))}
                  </select>
                </label>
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
            ) : (
              roles[modal] && (
                <>
                  {fields(modal)}
                  {conflict}
                  <button
                    className="primary"
                    disabled={busy || staleDraft}
                    onClick={save}
                  >
                    Save agent
                  </button>
                </>
              )
            )}
            {error && !staleDraft && <p className="warning">{error}</p>}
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
