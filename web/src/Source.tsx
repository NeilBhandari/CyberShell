import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  Check,
  Copy,
  FileCode2,
  FolderOpen,
  LockKeyhole,
  Network,
  RefreshCw,
  Search,
} from "lucide-react";
import { api, type Project } from "./api";

type Snapshot = {
  paths: string[];
  path: string;
  text: string;
  language: string;
  changed: boolean;
};
const chunk = 250;

// Render text nodes only. A project's HTML and comments must stay inert.
function highlight(text: string, language: string) {
  if (text.length > 1800 || language === "Text") return text;
  const comment =
    language === "Python" ||
    language === "Ruby" ||
    language === "YAML" ||
    language === "TOML"
      ? "#"
      : "//";
  const tokens =
    /("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|#|\/\/|\b(?:export|import|from|return|def|let|const|var|function|class|async|await|for|in|of|if|else|elif|switch|case|while|break|continue|try|except|catch|raise|throw|public|private|interface|type|new|as|assert|and|or|not|is|pass|with)\b|\b(?:\d+(?:\.\d+)?|True|False|None|true|false|null)\b|\b\w+(?=\())/g;
  const parts = text.split(tokens);
  const stop = parts.findIndex((s, i) => i % 2 === 1 && s === comment);
  if (stop !== -1) parts.splice(stop, parts.length, parts.slice(stop).join(""));
  return parts.map((s, i) =>
    i % 2 === 0 ? (
      s
    ) : (
      <span
        key={i}
        className={
          i === stop
            ? "tok-comment"
            : /^["']/.test(s)
              ? "tok-string"
              : /^(?:\d|True|False|None|true|false|null)/.test(s)
                ? "tok-value"
                : parts[i + 1]?.startsWith("(")
                  ? "tok-fn"
                  : "tok-key"
        }
      >
        {s}
      </span>
    ),
  );
}

export function Source({
  project,
  route,
}: {
  project: Project;
  route: string;
}) {
  const query = new URLSearchParams(route.split("?")[1]);
  const file = query.get("file"),
    audit = query.get("audit"),
    line = Number(query.get("line"));
  const [data, load] = useState<Snapshot>(),
    [error, fail] = useState(""),
    [filter, search] = useState(""),
    [revision, reload] = useState(0),
    [copied, copy] = useState("");
  const [page, turn] = useState(0);
  const code = useRef<HTMLDivElement>(null);
  const base = "#Repositories/" + project.id;
  useEffect(() => {
    let live = true;
    const args = new URLSearchParams();
    if (file) args.set("file", file);
    if (audit) args.set("audit", audit);
    load(undefined);
    fail("");
    copy("");
    api<Snapshot>("projects/" + project.id + "/source?" + args)
      .then((source) => {
        if (!live) return;
        const valid =
          !source.changed &&
          Number.isInteger(line) &&
          line >= 1 &&
          line <= source.text.split("\n").length;
        turn(valid ? Math.floor((line - 1) / chunk) : 0);
        load(source);
      })
      .catch((e) => {
        if (live) fail(e.message);
      });
    return () => {
      live = false;
    };
  }, [
    file,
    project.id,
    project.revision,
    project.head,
    project.backup,
    project.pendingLocal,
    revision,
    audit,
    line,
  ]);
  useEffect(() => {
    const box = code.current;
    if (!box) return;
    const mark = box.querySelector<HTMLElement>(".cited");
    box.scrollTop = mark ? mark.offsetTop - box.clientHeight / 2 : 0;
    box.scrollLeft = 0;
  }, [data, page]);
  const lines = data?.text.split("\n") || [];
  if (lines.at(-1) === "") lines.pop();
  const shown = data?.paths.filter((p) =>
    p.toLowerCase().includes(filter.toLowerCase()),
  );
  return (
    <div className="stack">
      <div className="row wrap">
        <a className="link source-back" href="#Repositories">
          <ArrowLeft />
          All repositories
        </a>
        <div className="inline wrap">
          <a
            className="btn"
            href={
              base +
              "?" +
              new URLSearchParams({
                view: "graph",
                ...(data ? { file: data.path } : {}),
                ...(audit ? { audit } : {}),
              })
            }
          >
            <Network />
            Dependency graph
          </a>
          <small className="inline">
            <LockKeyhole />
            Read-only
          </small>
          <button
            disabled={!data && !error}
            onClick={() => reload(revision + 1)}
          >
            <RefreshCw />
            Refresh
          </button>
        </div>
      </div>
      {error ? (
        <p className="warning">
          {error}{" "}
          {file && (
            <a className="link" href={base}>
              Browse files
            </a>
          )}
        </p>
      ) : !data ? (
        <p>Loading source…</p>
      ) : (
        <>
          {data.changed && (
            <p className="warning">
              This file changed since the audit. You’re viewing the current
              version, so the original line is no longer highlighted.
            </p>
          )}
          <section className="card explorer">
            <div className="file-panel">
              <h2 className="inline section-title">
                <FolderOpen />
                Files <span className="tag">{data.paths.length}</span>
              </h2>
              <label className="input">
                <Search />
                <input
                  type="search"
                  aria-label="Filter files"
                  placeholder="Filter files…"
                  value={filter}
                  onChange={(e) => search(e.target.value)}
                />
              </label>
              <div className="file-list">
                {shown?.map((path) => (
                  <a
                    key={path}
                    title={path}
                    aria-current={path === data.path ? "page" : undefined}
                    href={
                      base +
                      "?" +
                      new URLSearchParams({
                        file: path,
                        ...(audit ? { audit } : {}),
                      })
                    }
                  >
                    <FileCode2 />
                    <span>{path}</span>
                  </a>
                ))}
                {!shown?.length && <small>No files match.</small>}
              </div>
            </div>
            <div className="source-panel">
              <div className="row source-head">
                <div>
                  <strong>{data.path}</strong>
                  <small>
                    {data.language} · {lines.length}{" "}
                    {lines.length === 1 ? "line" : "lines"}
                  </small>
                </div>
                <button
                  aria-label="Copy file"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(data.text);
                      copy("Copied");
                    } catch {
                      copy("Copy unavailable");
                    }
                  }}
                >
                  {copied === "Copied" ? <Check /> : <Copy />}
                  {copied || "Copy"}
                </button>
              </div>
              <div
                className="source-lines"
                ref={code}
                tabIndex={0}
                aria-label="File contents"
              >
                {!lines.length && <small>Empty file</small>}
                {lines
                  .slice(page * chunk, (page + 1) * chunk)
                  .map((s, index) => {
                    const n = page * chunk + index + 1;
                    return (
                      <div
                        key={n}
                        className={
                          "source-line " +
                          (!data.changed && line === n ? "cited" : "")
                        }
                      >
                        <span aria-hidden="true">{n}</span>
                        <code>
                          {s === "[REDACTED]" ? (
                            <span className="masked">[REDACTED]</span>
                          ) : (
                            highlight(s, data.language)
                          )}
                        </code>
                      </div>
                    );
                  })}
              </div>
              {lines.length > chunk && (
                <div className="row source-head">
                  <button disabled={page === 0} onClick={() => turn(page - 1)}>
                    Previous
                  </button>
                  <small>
                    {page * chunk + 1}–
                    {Math.min(lines.length, (page + 1) * chunk)}
                  </small>
                  <button
                    disabled={(page + 1) * chunk >= lines.length}
                    onClick={() => turn(page + 1)}
                  >
                    Next
                  </button>
                </div>
              )}
            </div>
          </section>
          <small>
            {audit
              ? "Viewing source for this audit, including its isolated fix candidate if present."
              : project.head
                ? "Viewing your approved CyberShell working copy."
                : project.github
                  ? "Showing a GitHub snapshot. Reimport the URL to update it."
                  : "Showing supported files from the local folder."}{" "}
            CyberShell masks suspected secrets and skips hidden files, links and
            common build folders.
          </small>
        </>
      )}
    </div>
  );
}
