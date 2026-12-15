import { useEffect, useState } from "react";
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
  RefreshCw,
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
  Agents: "Customize the instructions and Codex model for each role.",
  Settings: "Manage Codex defaults and execution limits for future audits.",
  Benchmarks: "Compare detection on the same four-file sample repository.",
  Usage: "Track measured Codex usage and execution budgets.",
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
    [consent, agree] = useState(false),
    [path, setPath] = useState("");
  const refresh = () =>
    api<State>("state")
      .then(set)
      .catch((e) => fail(e.message));
  const check = () => {
    setHealth(undefined);
    api<Health>("runtime")
      .then(setHealth)
      .catch((e) => fail(e.message));
  };
  const open = (name: string) => {
    fail("");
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
    check();
    api<Run[]>("comparison")
      .then(setComparison)
      .catch((e) => fail(e.message));
    const hash = () => {
      setRoute(location.hash.slice(1) || "Overview");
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
  }, [route, data?.settings]);
  if (!data || !draft)
    return (
      <div className="splash">
        <img width="42" src="/mark.svg" />
        {error || "Opening CyberShell…"}
      </div>
    );
  const { runs, projects, settings } = data,
    profiles = settings.profiles;
  const detail = runs.find((r) => r.id === route);
  const source = projects.find(
    (p) => route.split("?")[0] === "Repositories/" + p.id,
  );
  const page = detail
    ? "Audits"
    : source
      ? "Repositories"
      : route.startsWith("Findings/")
        ? "Findings"
        : nav[route]
          ? route
          : "Overview";
  const latest = runs.filter(
    (r, i) =>
      !r.benchmark &&
      r.state === "Completed" &&
      runs.findIndex(
        (a) =>
          a.project === r.project && a.state === "Completed" && !a.benchmark,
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
          : { project, mode, calls: budget, incremental, tests, consent },
      );
      go(result.id);
    });
  const save = () =>
    run(async () => {
      await api("settings", draft);
      open("");
      notify("Settings saved for future audits");
    });
  const modelOptions = [
    ...new Set([
      settings.model,
      draft.model,
      "gpt-6-luna",
      ...Object.keys(health?.models || {}),
    ]),
  ];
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
        <div className="pair">
          <label>
            Codex model
            <select
              value={value.model}
              onChange={(e) => patch("model", e.target.value)}
            >
              {role && (
                <option value="">Default · {pretty(draft.model)}</option>
              )}
              {modelOptions.map((m) => (
                <option value={m} key={m}>
                  {pretty(m)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Reasoning effort
            <select
              value={value.effort}
              onChange={(e) => patch("effort", e.target.value)}
            >
              {role && <option value="">Default · {draft.effort}</option>}
              {(
                health?.models[value.model || draft.model] || [
                  "low",
                  "medium",
                  "high",
                  "xhigh",
                  "max",
                ]
              ).map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
        </div>
        {!role && (
          <label>
            Custom Codex model ID
            <input
              value={draft.model}
              onChange={(e) => patch("model", e.target.value)}
              placeholder="gpt-6-luna"
            />
            <small>
              Must be available to your ChatGPT account. No automatic fallback.
            </small>
          </label>
        )}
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
          Saving approves this model and effort for future runs. Higher effort
          can use more ChatGPT allowance.
        </small>
      </>
    );
  };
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
                <td>{active(r).length}</td>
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
  const available = health?.models[settings.model]?.includes(settings.effort);
  return (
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
                  ? (source.sample ? "Sample repository" : "Local repository") +
                    " · Source code"
                  : detail
                    ? "Audit " +
                      detail.id +
                      " · " +
                      (detail.project === "sample"
                        ? "Sample repository"
                        : "Local repository")
                    : descriptions[page]}
              </p>
            </div>
            {page === "Settings" ? (
              <button className="primary" disabled={busy} onClick={save}>
                <Check />
                Save changes
              </button>
            ) : source ? (
              <button className="primary" onClick={() => newAudit(source.id)}>
                <Plus />
                New audit
              </button>
            ) : page === "Repositories" ? (
              <button
                className="primary"
                onClick={() => open("Import repository")}
              >
                <Plus />
                Import repository
              </button>
            ) : page === "Agents" ? (
              <button onClick={() => go("Settings")}>
                <SlidersHorizontal />
                Defaults
              </button>
            ) : page === "Benchmarks" ? (
              <button className="primary" onClick={() => open("Run benchmark")}>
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
          ) : detail ? (
            <AuditView key={detail.id} run={detail} action={action} />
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
                      <span>Codex CLI</span>
                      <i />{" "}
                      <span className="cap">{settings.effort} effort</span>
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
                  </div>
                  <code title={p.path}>
                    {p.sample ? "benchmarks/" + p.name : p.path}
                  </code>
                  <small>
                    {runs.filter((r) => r.project === p.id).length} audits ·{" "}
                    {p.imported || 0} imported advisories
                  </small>
                  <div className="row wrap project-actions">
                    <a className="btn" href={"#Repositories/" + p.id}>
                      <Code2 />
                      View code
                    </a>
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
            table(runs, "Audit history")
          ) : page === "Findings" ? (
            route.startsWith("Findings/") ? (
              <>
                <div className="row">
                  <small>
                    Latest completed audit per repository ·{" "}
                    {route.endsWith("Verified")
                      ? "Verified only"
                      : "Excludes rejected findings"}
                  </small>
                  <button onClick={() => go("Findings")}>Full history</button>
                </div>
                <Findings
                  runs={latest.map((r) => ({
                    ...r,
                    findings: active(r).filter(
                      (f) =>
                        !route.endsWith("Verified") || f.status === "Verified",
                    ),
                  }))}
                />
              </>
            ) : (
              <Findings runs={runs} />
            )
          ) : page === "Agents" ? (
            <>
              <section className="card row pad wrap">
                <div className="inline">
                  <Icon icon={Cpu} />
                  <div>
                    <h3>
                      {pretty(settings.model)} · {settings.effort}
                    </h3>
                    <small>
                      {health?.authenticated
                        ? available
                          ? "ChatGPT connected · Model listed"
                          : "Model or effort unavailable"
                        : health
                          ? "ChatGPT sign-in required"
                          : "Checking Codex…"}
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
                          (p.effort || settings.effort) +
                          " effort"
                        : "Disabled"}
                    </small>
                  </button>
                ))}
              </div>
            </>
          ) : page === "Settings" ? (
            <>
              <section className="card pad stack">
                <div className="row">
                  <h3>Default runtime</h3>
                  <button onClick={check}>
                    <RefreshCw />
                    Recheck
                  </button>
                </div>
                <div className="inline wrap">
                  <Badge>
                    {health?.authenticated
                      ? "Connected"
                      : health
                        ? "Offline"
                        : "Checking"}
                  </Badge>
                  {health?.version || "Codex CLI"} · ChatGPT subscription &nbsp;
                  / &nbsp;{" "}
                  {health?.docker
                    ? "pytest image ready"
                    : "pytest image unavailable"}
                </div>
                {fields()}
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
                          {[...new Set(r.usage.map((u) => u.model))].join(
                            ", ",
                          ) || "—"}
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
                  Recorded runs used the bundled sample. Each non-rejected file
                  and line pair counts once. A nearby line is a miss, even when
                  the description is correct. The false-positive denominator
                  includes all unlabeled lines. This small fixture does not
                  establish general accuracy.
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
                Import local repository
              </button>
              <label>Audit mode</label>
              <div className="modes">
                {["Quick", "Standard", "Deep"].map((m) => (
                  <button
                    key={m}
                    className={m === mode ? "selected" : ""}
                    onClick={() => {
                      select(m);
                      agree(false);
                    }}
                  >
                    {m}
                  </button>
                ))}
              </div>
              <small>
                {mode === "Quick"
                  ? "Local checks only. No Codex calls."
                  : mode === "Deep"
                    ? "Specialist review, verification and eligible patch proposals."
                    : "Targeted specialists and an independent evidence review."}
              </small>
              {mode !== "Quick" && (
                <label>
                  Maximum Codex attempts
                  <input
                    type="number"
                    min={1}
                    max={24}
                    value={budget}
                    onChange={(e) => limit(Number(e.target.value))}
                  />
                  <small>
                    {pretty(settings.model)} · {settings.effort} effort by
                    default · Role overrides apply
                  </small>
                </label>
              )}
              <label className="check">
                <input
                  type="checkbox"
                  checked={incremental}
                  onChange={(e) => inc(e.target.checked)}
                />
                Analyze only changed files when a baseline exists
              </label>
              <label className="check">
                <input
                  type="checkbox"
                  disabled={!health?.docker}
                  checked={tests}
                  onChange={(e) => test(e.target.checked)}
                />
                Run pytest in Docker{" "}
                {health?.docker ? "" : "· Image unavailable"}
              </label>
              {mode !== "Quick" && (
                <label className="check">
                  <input
                    type="checkbox"
                    checked={consent}
                    onChange={(e) => agree(e.target.checked)}
                  />
                  I authorize sending selected code from {current?.name} to
                  Codex using my ChatGPT allowance.
                </label>
              )}
              <button
                className="primary"
                disabled={
                  busy ||
                  !!running ||
                  !current ||
                  (mode !== "Quick" && !consent)
                }
                onClick={() => start()}
              >
                <Play />
                {running ? "Audit in progress" : "Start audit"}
              </button>
            </>
          ) : modal === "Import repository" ? (
            <>
              <label>
                Absolute folder path
                <input
                  autoFocus
                  placeholder="C:\Projects\my-app"
                  value={path}
                  onChange={(e) => {
                    setPath(e.target.value);
                    agree(false);
                  }}
                />
              </label>
              <small>
                Paste the full path of a folder on this computer. For GitHub
                projects, clone the repository first. CyberShell saves the path
                and reads the current files on each audit.
              </small>
              <label className="check">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(e) => agree(e.target.checked)}
                />
                I have permission to review this folder.
              </label>
              <button
                disabled={!path || !consent || busy}
                className="primary"
                onClick={() =>
                  run(async () => {
                    const p = await api<{ id: string }>("projects", {
                      path,
                      authorized: true,
                    });
                    setPath("");
                    notify(
                      "Repository connected. Choose an audit or close to browse the code.",
                    );
                    go("Repositories/" + p.id);
                    newAudit(p.id);
                  })
                }
              >
                Import and configure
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
                Import a local folder from Repositories or use the included
                orbit-api sample. The first sample audit runs locally when the
                server starts.
              </p>
              <p>
                Quick runs local checks. Standard adds Codex specialists. Deep
                can suggest patches for verified QA issues. Inspect the audit to
                export a report or approve a proposed diff.
              </p>
              <p>
                Change the default model in Settings or customize each role
                under Agents. The CLI must be signed in with ChatGPT. Keep
                private code out of AI audits unless sharing is authorized.
              </p>
              <button onClick={() => go("Settings")}>
                Open settings
                <ArrowRight />
              </button>
            </>
          ) : modal === "Run benchmark" ? (
            <>
              <p>
                Run one approach on the bundled sample with fixed settings. Both
                agent modes use GPT-6 Luna at low effort.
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
  );
}
createRoot(document.getElementById("root")!).render(<App />);
