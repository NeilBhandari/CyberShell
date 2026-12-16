import { createContext, useContext, useState } from "react";
import { createPortal } from "react-dom";
import {
  Wrench,
  TriangleAlert,
  Download,
  GitBranch,
  FolderOutput,
  Undo2,
  ShieldCheck,
  CheckCircle2,
  Copy,
  Archive,
} from "lucide-react";
import {
  api,
  sameSource,
  download,
  destination,
  deferred,
  alive,
  type Finding,
  type Run,
  type Project,
  type State,
} from "./api";
import { Modal } from "./components";
import "./actions.css";

export const Workspace = createContext<{
  data: State;
  docker: boolean;
  webDocker?: boolean;
  javaDocker?: boolean;
  refresh: () => Promise<void>;
  go: (id: string) => void;
}>(null!);

export function useDialog() {
  const [open, show] = useState(false),
    [busy, wait] = useState(false),
    [error, fail] = useState("");
  async function act(fn: () => Promise<void>) {
    wait(true);
    fail("");
    try {
      await fn();
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return {
    open,
    show,
    busy,
    error,
    act,
    close: () => {
      if (!busy) show(false);
    },
  };
}

export function FixAction({
  r,
  f,
  onStarted,
  initialNotes,
}: {
  r: Run;
  f: Finding;
  onStarted?: () => void;
  initialNotes?: string;
}) {
  const { data, refresh, docker, webDocker, javaDocker, go } =
    useContext(Workspace);
  const webSuite = r.webCheck && r.webCheck !== "off";
  const available =
    webSuite || r.javaCheck
      ? (!webSuite || !!webDocker) &&
        (!r.javaCheck || !!javaDocker) &&
        (!r.executePython || docker)
      : docker;
  const { settings: s } = data;
  const { open, show, busy, error, act, close } = useDialog();
  const [notes, setNotes] = useState(
      f.dependency || f.role === "Dependency" ? "" : (initialNotes ?? ""),
    ),
    [ack, accept] = useState(false),
    [tests, test] = useState(false),
    [version, setVersion] = useState("");
  const large = f.fixSize === "Large";
  const project = data.projects.find((p) => p.id === r.project);
  const existing = data.runs.find(
    (a) =>
      a.fix &&
      a.project === r.project &&
      ((a.fix.audit === r.id && a.fix.issue === f.id) ||
        (!!f.issueKey && a.fix.issueKey === f.issueKey)) &&
      sameSource(a, r) &&
      a.scopeDigest === r.scopeDigest &&
      (a.state === "Paused" ||
        (a.state === "Completed" &&
          a.patches.some((p) => p.state === "Pending"))),
  );
  const prior = data.runs.find(
    (a) => a.fix?.issue === f.id && a.fix.audit === r.id,
  );
  if (deferred(f))
    return <small>Reopen this finding before requesting a fix.</small>;
  if (f.afterFix)
    return (
      <p className="warning">
        Detected after <b>Fix it now</b> for{" "}
        <a
          className="link"
          href={"#" + f.afterFix.audit + "/finding/" + f.afterFix.issue}
        >
          {f.afterFix.title} · #{f.afterFix.issue}
        </a>
        .{" "}
        <a className="link" href={"#" + r.id}>
          Inspect the withheld change
        </a>
      </p>
    );
  if (f.carriedFrom)
    return (
      <p>
        Carried from{" "}
        <a className="link" href={"#" + f.carriedFrom + "/finding/" + f.id}>
          audit {f.carriedFrom}
        </a>
        . Run a full audit before fixing.
      </p>
    );
  if (f.fixedBy)
    return (
      <a className="link" href={"#" + f.fixedBy}>
        View applied fix
      </a>
    );
  if (["Partial", "Inconclusive"].includes(r.state))
    return <p>Complete a fresh audit before requesting a fix.</p>;
  if (
    f.status === "Rejected" ||
    r.benchmark ||
    r.state !== "Completed" ||
    r.fix
  )
    return null;
  const stale = !project || !sameSource(project, r);
  if (existing && !stale)
    return (
      <div className="fix-row row wrap">
        <span>
          {existing.state === "Paused"
            ? "A fix is paused."
            : "A proposed fix is ready for review."}
        </span>
        <a
          className="btn"
          href={
            "#" + existing.id + (existing.state === "Paused" ? "" : "/patches")
          }
        >
          Open existing fix
        </a>
      </div>
    );
  const manual = f.fixSize === "Manual";
  const disabled = stale || manual || !s.profiles.Remediation.enabled;
  return (
    <>
      <div className={"fix-row row wrap " + (large ? "caution" : "")}>
        <div className="grow">
          <strong>
            {large && <TriangleAlert />}
            {manual
              ? "Manual review"
              : large
                ? "Large fix · Proceed with caution"
                : "Small fix"}
          </strong>
          <small>
            {stale
              ? "The working copy changed. Run a new audit first."
              : !s.profiles.Remediation.enabled
                ? "Enable Remediation under Agents."
                : f.caution}
          </small>
          {prior && (
            <a className="link" href={"#" + prior.id}>
              Latest fix · {prior.patches[0]?.state || prior.state}
            </a>
          )}
        </div>
        {!disabled && (
          <button
            className="primary"
            disabled={data.runs.some(alive)}
            onClick={() => {
              setVersion(data.settingsVersion);
              accept(false);
              test(!!r.tests.length);
              show(true);
            }}
          >
            <Wrench />
            Fix it now
          </button>
        )}
      </div>
      {open &&
        createPortal(
          <Modal title="Fix it now" close={close}>
            <div>
              <h3>{f.title}</h3>
              <small>
                {r.name} / {f.path}:{f.line} · #{f.id}
              </small>
            </div>
            {large && (
              <label className="check warning">
                <input
                  type="checkbox"
                  checked={ack}
                  onChange={(e) => accept(e.target.checked)}
                />
                I understand this is a large fix. {f.caution}
              </label>
            )}
            <label>
              {f.dependency || f.role === "Dependency"
                ? "Reviewed version"
                : "Engineer notes · Optional"}
              <textarea
                rows={3}
                value={notes}
                maxLength={1000}
                onChange={(e) => setNotes(e.target.value)}
                placeholder={
                  f.dependency || f.role === "Dependency"
                    ? "Enter the exact approved version, e.g. 2.4.1"
                    : "What behavior should the agent preserve?"
                }
              />
            </label>
            {project?.authenticated && (
              <p className="warning">
                GitHub CLI import. Confirm you can share this code and the
                proposed fix with the selected models.
              </p>
            )}
            <div className="review-summary">
              <strong>
                Repair and self-review · {s.secondary ? 3 : 2} calls
              </strong>
              <small>
                {destination({
                  ...s,
                  model: s.profiles.Remediation.model || s.model,
                  effort: s.profiles.Remediation.effort || s.effort,
                })}
              </small>
              {s.secondary && (
                <small>Second opinion · {destination(s.secondary)}</small>
              )}
            </div>
            <label className="check">
              <input
                type="checkbox"
                checked={tests}
                disabled={!available || !!r.tests.length}
                onChange={(e) => test(e.target.checked)}
              />
              {webSuite || r.javaCheck
                ? "Repeat project checks before and after in Docker"
                : "Run pytest before and after in Docker"}
              {r.tests.length > 0 && " · Required to repeat the original tests"}
              {r.generatedTests &&
                " · Includes any generated tests approved for this audit"}
              {!available && " · Image unavailable"}
            </label>
            <small>
              Starting sends the finding, notes, prior fix feedback, code
              excerpts, diff and check results to the models above. You approve
              the reviewed change before it enters the working copy.
            </small>
            {version !== data.settingsVersion && (
              <p className="warning">
                Connection or settings changed. Reopen this fix to confirm the
                current models.
              </p>
            )}
            {error && <p className="warning">{error}</p>}
            <button
              className="primary"
              disabled={
                busy ||
                version !== data.settingsVersion ||
                (large && !ack) ||
                (tests && !available) ||
                ((f.dependency || f.role === "Dependency") && !notes.trim())
              }
              onClick={() =>
                act(async () => {
                  const result = await api<{ id: string }>(
                    "audits/" + r.id + "/fix/" + f.id,
                    {
                      consent: true,
                      acknowledged: ack,
                      notes,
                      tests,
                      settingsVersion: version,
                    },
                  ).finally(refresh);
                  show(false);
                  onStarted?.();
                  go(result.id);
                })
              }
            >
              <Wrench />
              Start fix and review
            </button>
          </Modal>,
          document.body,
        )}
    </>
  );
}

type Delivery = {
  head?: string;
  prefix?: string;
  patch: string;
  paths: string[];
  branch: string;
  cli: boolean;
};
type LocalPreview = Delivery & { review: string };
type LocalResult = { count: number; outcome: string; backup?: string };

function LocalChanges({ project: p }: { project: Project }) {
  const { refresh } = useContext(Workspace);
  const { open, show, busy, error, act, close } = useDialog();
  const [preview, setPreview] = useState<LocalPreview>();
  const [result, setResult] = useState<LocalResult>();
  const [undoing, setUndoing] = useState(false);
  const base = "projects/" + p.id + "/local";
  const backup = p.pendingLocal || p.backup;
  const recovery = !!p.pendingLocal;
  const undo = recovery || (!p.head && !!backup);
  const submit = (rollback: boolean, id?: string) => {
    show(true);
    setUndoing(rollback);
    setResult(undefined);
    act(async () => {
      try {
        const reply = await api<LocalResult>(
          base + (rollback ? "/rollback" : "/apply"),
          rollback
            ? { backup: id, confirm: true }
            : { head: preview?.head, review: preview?.review, confirm: true },
        );
        setResult(reply);
      } finally {
        await refresh();
      }
    });
  };
  function review() {
    setPreview(undefined);
    setResult(undefined);
    setUndoing(false);
    show(true);
    act(async () => setPreview(await api<LocalPreview>(base)));
  }
  if (p.github || p.sample) return null;
  return (
    <>
      {(p.head || backup) && (
        <button
          className={undo ? "" : "primary"}
          disabled={busy}
          onClick={() => (undo ? submit(true, backup) : review())}
        >
          {undo ? <Undo2 /> : <FolderOutput />}
          {recovery
            ? "Recover local files"
            : undo
              ? "Roll back last apply"
              : "Apply to original repository"}
        </button>
      )}
      {open && (
        <Modal
          title={
            result
              ? "Local files updated"
              : undoing
                ? "Local rollback"
                : "Review local changes"
          }
          close={close}
        >
          <div className="local-target">
            <small>Destination folder</small>
            <code>{p.path}</code>
          </div>
          {result ? (
            <div className="stack">
              <div className="review-summary">
                <strong className="inline connection-ok">
                  <CheckCircle2 />
                  {result.outcome}
                </strong>
                <small>
                  {result.count} {result.count === 1 ? "file" : "files"} · No
                  Git commit or push. Run a new audit to check the current
                  files.
                </small>
              </div>
              {!undoing && result.backup && (
                <small>
                  You can roll back here or from Repositories. CyberShell will
                  stop if an affected file has changed.
                </small>
              )}
              <div className="row wrap">
                {!undoing && result.backup && (
                  <button
                    disabled={busy}
                    onClick={() => submit(true, result.backup)}
                  >
                    <Undo2 />
                    Roll back
                  </button>
                )}
                <button className="primary" disabled={busy} onClick={close}>
                  Done
                </button>
              </div>
            </div>
          ) : (
            <>
              {!undoing && preview && (
                <>
                  <div className="local-diff">
                    <div className="row wrap">
                      <strong>Approved changes</strong>
                      <span className="tag">
                        {preview.paths.length}{" "}
                        {preview.paths.length === 1 ? "file" : "files"}
                      </span>
                    </div>
                    <pre tabIndex={0} aria-label="Full local diff">
                      {preview.patch.split("\n").map((line, i) => (
                        <span
                          key={i}
                          className={
                            line.startsWith("@@")
                              ? "hunk"
                              : line.startsWith("+++") || line.startsWith("---")
                                ? "file"
                                : line.startsWith("+")
                                  ? "added"
                                  : line.startsWith("-")
                                    ? "removed"
                                    : ""
                          }
                        >
                          {line + "\n"}
                        </span>
                      ))}
                    </pre>
                  </div>
                  <div className="review-summary">
                    <strong className="inline">
                      <ShieldCheck />
                      Automatic backup
                    </strong>
                    <small>
                      CyberShell checks the audited files again and saves the
                      originals in its local database before writing. Close
                      editors with unsaved changes first.
                    </small>
                  </div>
                  <small>
                    Only the files in this diff will be replaced. Your changes
                    stay local and unstaged.
                  </small>
                </>
              )}
              {busy && (
                <small role="status">
                  {undoing
                    ? "Restoring the backup…"
                    : preview
                      ? "Backing up and applying changes…"
                      : "Checking local files…"}
                </small>
              )}
              {error && (
                <p className="warning" role="alert">
                  {error}
                </p>
              )}
              <div className="actions">
                <button disabled={busy} onClick={close}>
                  {error ? "Close dialog" : "Cancel"}
                </button>
                {!undoing && preview && !error && (
                  <button
                    className="primary"
                    disabled={busy || preview.head !== p.head}
                    onClick={() => submit(false)}
                  >
                    <FolderOutput />
                    Apply to original repository
                  </button>
                )}
              </div>
            </>
          )}
        </Modal>
      )}
    </>
  );
}

export function ExportButton({ project: p }: { project: Project }) {
  const { refresh } = useContext(Workspace);
  const { open, show, busy, error, act, close } = useDialog();
  const [info, setInfo] = useState<Delivery>(),
    [confirm, setConfirm] = useState(""),
    [url, setUrl] = useState(""),
    [notice, tell] = useState(""),
    [preview, setPreview] = useState<import("./api").Scope>(),
    [opened, setOpened] = useState<Project>(),
    [reset, setReset] = useState(false);
  const base = "projects/" + p.id + "/";
  const filename = "cybershell-" + p.head + ".patch";
  const commands = info
    ? [
        "git switch -c " + info.branch + (p.revision ? " " + p.revision : ""),
        "git apply --check " + filename,
        "git apply --index " + filename,
        "git diff --cached",
        'git commit -m "Apply reviewed CyberShell fixes"',
        "git push -u origin " + info.branch,
      ].join("\n")
    : "";
  const exportPath =
    base +
    "export?" +
    new URLSearchParams({
      head: p.head || "",
      revision: p.revision || "",
      ...(opened?.authenticated ? { authenticated: "true" } : {}),
    });
  async function zip() {
    const res = await fetch(
      "/api/" + exportPath + (preview ? "&scope=" + preview.scope : ""),
    );
    if (!res.ok) throw Error((await res.json()).detail);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await res.blob());
    a.download = p.name.split("/").pop() + ".zip";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    tell(
      "ZIP downloaded · " +
        res.headers.get("X-Omitted") +
        " files filtered in included folders.",
    );
  }
  return (
    <>
      <LocalChanges project={p} />
      <button
        onClick={() => {
          show(true);
          tell("");
          setInfo(undefined);
          setPreview(undefined);
          setConfirm("");
          setOpened(p);
          setReset(false);
          setUrl("");
          act(async () => setInfo(await api<Delivery>(base + "delivery")));
        }}
      >
        <Download />
        Export
      </button>
      {open && (
        <Modal title="Export repository" close={close}>
          {!opened ||
          opened.id !== p.id ||
          !!opened.authenticated !== !!p.authenticated ||
          !sameSource(opened, p) ? (
            <p className="warning">
              The source changed. Close and reopen Export to review the current
              copy.
            </p>
          ) : (
            <>
              <div>
                <h3>{p.name}</h3>
                <small>
                  {p.revision
                    ? (p.authenticated ? "GitHub CLI · " : "GitHub · ") +
                      p.revision.slice(0, 10)
                    : p.sample
                      ? "Sample repository"
                      : "Local repository"}
                  {p.head
                    ? " · Approved working copy"
                    : p.backup
                      ? " · Changes applied locally"
                      : " · Original source"}
                </small>
              </div>
              <button
                disabled={busy}
                onClick={() =>
                  act(async () =>
                    setPreview(
                      await api<import("./api").Scope>(
                        exportPath + "&preview=true",
                      ),
                    ),
                  )
                }
              >
                {preview ? "Refresh ZIP preview" : "Preview ZIP contents"}
              </button>
              {preview && (
                <div className="scope-panel">
                  <strong>
                    {preview.paths.length} files · {preview.excluded} filtered
                  </strong>
                  <div className="scope-list">
                    {preview.paths.map((path) => (
                      <code key={path}>{path}</code>
                    ))}
                  </div>
                </div>
              )}
              <button
                className="primary"
                disabled={busy}
                onClick={() => act(zip)}
              >
                <Archive />
                Download ZIP
              </button>
              <small>
                Includes approved edits. Skips Git history, generated folders,
                most hidden files and likely secrets. Review contents before
                sharing.
                {p.github &&
                  (p.authenticated
                    ? " Downloads the pinned commit using your active GitHub CLI login."
                    : " Downloads the pinned snapshot from GitHub.")}
              </small>
              {notice && (
                <small className="connection-ok" role="status">
                  {notice}
                </small>
              )}
              {info?.patch && (
                <>
                  <details className="delivery">
                    <summary>
                      Review changes · {info.paths.length} files
                    </summary>
                    <pre>{info.patch}</pre>
                  </details>
                  <div className="row wrap">
                    <button onClick={() => download(info.patch, filename)}>
                      <Download />
                      Save patch
                    </button>
                    <button
                      onClick={() =>
                        act(async () => {
                          await navigator.clipboard.writeText(commands);
                          tell("Git commands copied.");
                        })
                      }
                    >
                      <Copy />
                      Copy Git commands
                    </button>
                  </div>
                  <details className="delivery">
                    <summary>Apply in your checkout</summary>
                    <small>
                      {info.prefix && (
                        <>
                          Patch paths include <code>{info.prefix}</code>.{" "}
                        </>
                      )}
                      Place the patch at the root of a clean checkout with
                      origin configured. Run one line at a time. Stop on errors
                      and inspect the diff before committing.
                    </small>
                    <pre>{commands}</pre>
                  </details>
                  {p.github && (
                    <div className="stack review-summary">
                      <h3>Publish a new GitHub branch</h3>
                      <code>{info.branch}</code>
                      <small>
                        Only the approved changes above will be committed on{" "}
                        {p.revision?.slice(0, 10)}. This may trigger GitHub
                        Actions. The default branch stays unchanged.
                      </small>
                      {!info.cli ? (
                        <small>
                          Install GitHub CLI, run gh auth login and restart
                          CyberShell, or use the commands above.
                        </small>
                      ) : url ? (
                        <a
                          className="link"
                          href={url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Compare on GitHub and open a pull request
                        </a>
                      ) : (
                        <>
                          <label>
                            Type {p.name} to confirm
                            <input
                              value={confirm}
                              onChange={(e) => setConfirm(e.target.value)}
                            />
                          </label>
                          <button
                            disabled={
                              busy || confirm !== p.name || info.head !== p.head
                            }
                            onClick={() =>
                              act(async () => {
                                const result = await api<{ url: string }>(
                                  base + "publish",
                                  {
                                    repo: confirm,
                                    head: info.head,
                                    revision: p.revision,
                                  },
                                );
                                setUrl(result.url);
                              })
                            }
                          >
                            <GitBranch />
                            Publish branch
                          </button>
                        </>
                      )}
                    </div>
                  )}
                </>
              )}
              {p.head && (
                <details className="delivery">
                  <summary>Restore original source</summary>
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={reset}
                      onChange={(e) => setReset(e.target.checked)}
                    />
                    I saved my edits. Remove the working copy from future
                    exports and audits. Audit history stays available.
                  </label>
                  <button
                    disabled={!reset || busy}
                    onClick={() =>
                      act(async () => {
                        await api(base + "restore", {
                          head: opened.head,
                        }).finally(refresh);
                        show(false);
                      })
                    }
                  >
                    Restore original
                  </button>
                </details>
              )}
            </>
          )}
          {error && <p className="warning">{error}</p>}
        </Modal>
      )}
    </>
  );
}
