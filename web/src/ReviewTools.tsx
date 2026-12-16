import { useState } from "react";
import {
  Archive,
  GitPullRequest,
  FlaskConical,
  ArrowRight,
  BookmarkPlus,
  Trash2,
} from "lucide-react";
import {
  api,
  thresholds,
  type Threshold,
  type Run,
  type Scope,
  type SavedTest,
} from "./api";
import { Modal } from "./components";
import { useDialog } from "./Actions";
import "./reviews.css";

type Item = {
  id: string;
  path: string;
  line: number;
  rule: string;
  severity: string;
  status: string;
};
type Snapshot = {
  revision: string;
  findings: Item[];
  files: { path: string; check: string }[];
  skipped: number;
};
type Comparison = {
  blockAt: Threshold;
  blocking: number;
  warnings: number;
  state: string;
  repo: string;
  number: string;
  reviewId: string;
  comment: string;
  groups: Record<string, string[]>;
  limitations?: string[];
  changedChecked?: number;
  base: Snapshot;
  head: Snapshot;
};
const finished = (run: Run) =>
  ["Completed", "Inconclusive", "Partial"].includes(run.state);

export function ScopeFiles({ scope }: { scope: Scope }) {
  const [language, setLanguage] = useState("");
  const menu = scope.ruleMenu ?? {};
  const active = menu[language];
  return (
    <>
      {Object.keys(menu).length > 0 && (
        <div className="language-preview">
          <label>
            Preview by language
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
            >
              <option value="">All languages ({scope.paths.length})</option>
              {Object.entries(menu).map(([name, entry]) => (
                <option key={name} value={name}>
                  {name} ({entry.paths.length})
                </option>
              ))}
            </select>
          </label>
          <small>Filtering this list leaves the audit scope unchanged.</small>
          {!!active?.rules.length && (
            <div className="language-rules">
              <strong>Checks beyond syntax</strong>
              <ul>
                {active.rules.map((rule) => (
                  <li key={rule}>{rule}</li>
                ))}
              </ul>
              {language === "SQL" && (
                <small>
                  SQL files are parsed offline. A suffix like{" "}
                  <code>.tsql.sql</code> or <code>.mysql.sql</code> selects the
                  dialect.
                </small>
              )}
            </div>
          )}
        </div>
      )}
      <div className="scope-list" key={language}>
        {(active?.paths ?? scope.paths).map((path) => (
          <div key={path}>
            <code>{path}</code>
            <small>{scope.coverage?.[path]}</small>
          </div>
        ))}
      </div>
    </>
  );
}

export function Evidence({ run }: { run: Run }) {
  if (!finished(run)) return null;
  return (
    <a
      className="btn"
      href={"/api/audits/" + run.id + "/evidence"}
      download
      title="Markdown and JSON with relative paths, hashes, decisions and test IDs. No source or logs."
    >
      <Archive />
      Evidence ZIP
    </a>
  );
}

export function ThresholdChoice({
  value,
  onChange,
  disabled = false,
}: {
  value: Threshold;
  onChange: (value: Threshold) => void;
  disabled?: boolean;
}) {
  return (
    <label>
      Block on new findings at or above
      <select
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value as Threshold)}
      >
        {thresholds.map((t) => (
          <option key={t}>{t}</option>
        ))}
      </select>
    </label>
  );
}

export function PullReview({
  defaultThreshold,
}: {
  defaultThreshold: Threshold;
}) {
  const [threshold, choose] = useState(defaultThreshold);
  const { open, show, busy, error, act, close } = useDialog();
  const [url, edit] = useState(""),
    [result, set] = useState<Comparison>(),
    [confirm, type] = useState(""),
    [posted, done] = useState(false);
  const ref = result ? result.repo + "#" + result.number : "";
  const items = new Map(
    [...(result?.base.findings || []), ...(result?.head.findings || [])].map(
      (f) => [f.id, f],
    ),
  );
  return (
    <>
      <button
        onClick={() => {
          if (!result) choose(defaultThreshold);
          show(true);
        }}
      >
        <GitPullRequest />
        Review a PR
      </button>
      {open && (
        <Modal title="Review a pull request" close={close}>
          <div className="stack pr-view">
            {!result ? (
              <>
                <label>
                  Public GitHub pull request
                  <input
                    type="url"
                    placeholder="https://github.com/owner/repo/pull/42"
                    value={url}
                    disabled={busy}
                    onChange={(e) => edit(e.target.value)}
                  />
                </label>
                <ThresholdChoice
                  value={threshold}
                  onChange={choose}
                  disabled={busy}
                />
                <small>
                  Quick checks compare the common ancestor and proposed commit.
                  CyberShell downloads both public snapshots. No code runs, no
                  model calls and no automatic posts.
                </small>
                <button
                  className="primary"
                  disabled={busy || !url.trim()}
                  onClick={() =>
                    act(async () => {
                      set(
                        await api<Comparison>("pulls", {
                          url: url.trim(),
                          blockAt: threshold,
                          authorized: true,
                        }),
                      );
                      done(false);
                      type("");
                    })
                  }
                >
                  {busy ? "Comparing revisions…" : "Compare revisions"}
                  <ArrowRight />
                </button>
              </>
            ) : (
              <>
                <div className="row wrap">
                  <strong>{ref}</strong>
                  <span className={"gate gate-" + result.state}>
                    {result.state}
                    {result.state === "Passed" && result.warnings > 0
                      ? " with warnings"
                      : ""}
                  </span>
                </div>
                <div className="revisions">
                  <code title={result.base.revision}>
                    {result.base.revision.slice(0, 9)}
                  </code>
                  <ArrowRight />
                  <code title={result.head.revision}>
                    {result.head.revision.slice(0, 9)}
                  </code>
                </div>
                <small>
                  New findings at {result.blockAt ?? threshold} or above block
                  this check. {result.blocking} blocking · {result.warnings}{" "}
                  below threshold. Unconfirmed items need review. No tests ran.
                </small>
                {result.limitations?.map((note) => (
                  <p className="warning" key={note}>
                    {note}
                  </p>
                ))}
                <small>
                  {result.changedChecked ?? 0} changed files checked
                </small>
                <details className="scope-panel">
                  <summary>
                    {result.head.files.length} eligible files ·{" "}
                    {result.head.skipped} skipped in head
                  </summary>
                  <div className="scope-list">
                    {result.head.files.map((f) => (
                      <div key={f.path}>
                        <code>{f.path}</code>
                        <small>{f.check}</small>
                      </div>
                    ))}
                  </div>
                </details>
                <div className="pr-groups">
                  {Object.entries(result.groups).map(([name, ids]) => (
                    <details key={name} open={name === "new" && !!ids.length}>
                      <summary>
                        {name[0].toUpperCase() + name.slice(1)}{" "}
                        <b>{ids.length}</b>
                      </summary>
                      {ids.map((id) => {
                        const f = items.get(id)!;
                        return (
                          <article key={id}>
                            <strong>{f.rule}</strong>
                            <small>
                              {f.severity} · {f.status}
                            </small>
                            <code>
                              {f.path}:{f.line}
                            </code>
                          </article>
                        );
                      })}
                      {!ids.length && <small>No items</small>}
                    </details>
                  ))}
                </div>
                <div className="row wrap">
                  {!posted && (
                    <a
                      className="btn"
                      href={"/api/pulls/" + result.reviewId + "/evidence"}
                      download
                    >
                      <Archive />
                      Evidence ZIP
                    </a>
                  )}
                  <button
                    disabled={busy}
                    onClick={() => {
                      choose(defaultThreshold);
                      set(undefined);
                    }}
                  >
                    New comparison
                  </button>
                </div>
                {posted ? (
                  <p role="status">Posted to {ref}.</p>
                ) : (
                  <details className="scope-panel">
                    <summary>Preview public comment</summary>
                    <pre>{result.comment}</pre>
                    <small>
                      Uses your signed-in GitHub CLI account. Only the summary
                      above will be posted.
                    </small>
                    <label>
                      Type {ref} to confirm
                      <input
                        value={confirm}
                        onChange={(e) => type(e.target.value)}
                      />
                    </label>
                    <button
                      disabled={busy || confirm !== ref}
                      onClick={() =>
                        act(async () => {
                          await api("pulls/" + result.reviewId + "/publish", {
                            approved: true,
                            confirm,
                          });
                          done(true);
                        })
                      }
                    >
                      Post public comment
                    </button>
                  </details>
                )}
              </>
            )}
            {error && (
              <p role="alert" className="warning">
                {error}
              </p>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}

export function KeepTest({ run }: { run: Run }) {
  const { open, show, close, error, busy, act } = useDialog();
  const [input, enter] = useState(""),
    [expected, expect] = useState(""),
    [saved, set] = useState<SavedTest>();
  if (!finished(run) || !run.generated || run.benchmark) return null;
  return (
    <>
      {saved ? (
        <p role="status">
          Saved for future audits · {saved.observed} in the original baseline
        </p>
      ) : (
        <button onClick={() => show(true)}>
          <BookmarkPlus />
          Keep regression test
        </button>
      )}
      {open && (
        <Modal title="Keep regression test" close={close}>
          <p>
            Review the entire generated file. Saving it is separate from
            approving a fix. You choose when to rerun it in Docker.
          </p>
          <pre>{run.generated}</pre>
          <label>
            Input that reproduces the issue
            <input
              value={input}
              onChange={(e) => enter(e.target.value)}
              maxLength={300}
              placeholder="e.g. subtotal of 100"
            />
          </label>
          <label>
            Expected result
            <input
              value={expected}
              onChange={(e) => expect(e.target.value)}
              maxLength={300}
              placeholder="e.g. shipping is free"
            />
          </label>
          <small>
            These notes stay local. They do not change the test code.
          </small>
          {error && (
            <p role="alert" className="warning">
              {error}
            </p>
          )}
          <button
            className="primary"
            disabled={busy || !input.trim() || !expected.trim()}
            onClick={() =>
              act(async () => {
                set(
                  await api<SavedTest>("audits/" + run.id + "/keep", {
                    approved: true,
                    input,
                    expected,
                  }),
                );
                show(false);
              })
            }
          >
            Approve and save test
          </button>
        </Modal>
      )}
    </>
  );
}

export function SavedTests({ project }: { project: string }) {
  const { open, show, close, error, busy, act } = useDialog();
  const [suites, set] = useState<SavedTest[]>([]),
    [remove, select] = useState("");
  const base = "projects/" + project + "/saved-tests";
  return (
    <>
      <button
        onClick={() => {
          show(true);
          select("");
          set([]);
          act(async () => set(await api<SavedTest[]>(base)));
        }}
      >
        <FlaskConical />
        Saved tests
      </button>
      {open && (
        <Modal title="Saved regression tests" close={close}>
          {error && (
            <p role="alert" className="warning">
              {error}
            </p>
          )}
          {!suites.length && !busy && (
            <p>
              Save a generated pytest file from an audit’s Tests tab. Select it
              in New audit to rerun it on the current source.
            </p>
          )}
          {suites.map((t) => (
            <details className="scope-panel" key={t.id}>
              <summary>
                {t.input} → {t.expected}
              </summary>
              <small>
                Original baseline · {t.observed} · Audit {t.audit}
              </small>
              <pre>{t.source}</pre>
              {remove === t.id ? (
                <>
                  <p>
                    Remove this test from future audits? Historical results stay
                    in place.
                  </p>
                  <button
                    disabled={busy}
                    onClick={() =>
                      act(async () => {
                        await api(base + "/" + t.id + "/remove", {
                          confirm: true,
                        });
                        set(suites.filter((x) => x.id !== t.id));
                        select("");
                      })
                    }
                  >
                    Confirm removal
                  </button>
                </>
              ) : (
                <button onClick={() => select(t.id)}>
                  <Trash2 />
                  Remove saved test
                </button>
              )}
            </details>
          ))}
        </Modal>
      )}
    </>
  );
}

export function ProjectChecks({
  scope,
  python,
  saved,
  choose,
  java,
  setJava,
  javaReady,
  engineReady,
  web,
  setWeb,
  ready,
}: {
  scope: Scope;
  python: boolean;
  saved: string[];
  choose: (s: string[]) => void;
  java: boolean;
  setJava: (selected: boolean) => void;
  javaReady: boolean;
  engineReady: boolean;
  web: string;
  setWeb: (s: string) => void;
  ready: boolean;
}) {
  const hasWeb = scope.paths.some((p) => /\.[cm]?[jt]sx?$/i.test(p));
  return (
    <>
      {!!scope.saved?.length && (
        <details className="scope-panel" open={python}>
          <summary>Saved regression tests · {saved.length} selected</summary>
          {!python && <small>Enable pytest to include saved tests.</small>}
          {scope.saved.map((t) => (
            <label className="check" key={t.id}>
              <input
                type="checkbox"
                checked={saved.includes(t.id)}
                disabled={!python}
                onChange={(e) =>
                  choose(
                    e.target.checked
                      ? [...saved, t.id]
                      : saved.filter((id) => id !== t.id),
                  )
                }
              />
              <span>
                {t.input} → {t.expected}
                <small>Original baseline · {t.observed}</small>
              </span>
            </label>
          ))}
        </details>
      )}
      {scope.paths.some((path) => path.endsWith(".java")) && (
        <>
          <label className="check">
            <input
              type="checkbox"
              disabled={!javaReady}
              checked={java}
              onChange={(e) => setJava(e.target.checked)}
            />
            Compile Java in Docker{" "}
            {javaReady || !engineReady ? "" : "· Image unavailable"}
          </label>
          {!engineReady ? null : javaReady ? (
            java && (
              <small>
                Docker receives eligible Java sources. The compiler targets Java
                21 with annotation processing off. It skips tests and uses only
                the standard library.
              </small>
            )
          ) : (
            <small>
              Build the Java image and refresh Settings for compiler
              diagnostics.
              <code className="build-hint">
                docker build -t cybershell-java:1 runner/java
              </code>
            </small>
          )}
        </>
      )}
      {hasWeb && (
        <>
          <label>
            JavaScript and TypeScript · Docker
            <select
              value={web}
              disabled={!ready}
              onChange={(e) => setWeb(e.target.value)}
            >
              <option value="off">Local syntax and logic checks</option>
              <option value="types">
                Type-check JavaScript and TypeScript
              </option>
              <option value="tests">Node project tests</option>
              <option value="both">Compiler and Node tests</option>
            </select>
          </label>
          {!engineReady ? null : !ready ? (
            <small>
              For isolated checks, build the web image and refresh Settings.
              <code className="build-hint">
                docker build -t cybershell-web:2 -f runner/web/Dockerfile .
              </code>
            </small>
          ) : (
            web !== "off" && (
              <small>
                Docker receives eligible JS and TS files. The compiler checks
                application files with fixed settings and reads JSDoc types.
                Node runs .test and .spec files using node:test. No project
                packages are installed.
              </small>
            )
          )}
        </>
      )}
    </>
  );
}
