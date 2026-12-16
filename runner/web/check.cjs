// The Docker image provides a fixed compiler and declaration set. Never load
// tsconfig plugins, package scripts or node_modules from the submitted project.
const fs = require("node:fs"),
  path = require("node:path"),
  { run } = require("node:test");
const ts = require("../../web/node_modules/typescript");
const { createHash } = require("node:crypto");
const root = process.cwd();
const rel = (p) => path.relative(root, p).split(path.sep).join("/");
const scripts = fs
  .readdirSync(root, { recursive: true, withFileTypes: true })
  .filter((entry) => entry.isFile() && /\.[cm]?[jt]sx?$/i.test(entry.name))
  .map((entry) => path.join(entry.parentPath, entry.name))
  .filter(
    (p) =>
      !/(^|\/)(node_modules|dist|build|coverage|vendor|\.[^/]+)\//.test(rel(p)),
  )
  .sort();
const result = {
  cases: Object.create(null),
  diagnostics: [],
  typescript: ts.version,
  node: process.versions.node,
  checked: [],
  complete: true,
};
function compile() {
  const trusted = path.resolve(__dirname, "../../web/node_modules");
  const options = {
    strict: true,
    noEmit: true,
    skipLibCheck: true,
    allowJs: true,
    checkJs: true,
    jsx: ts.JsxEmit.ReactJSX,
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ESNext,
    moduleResolution: ts.ModuleResolutionKind.Bundler,
    allowImportingTsExtensions: true,
    allowSyntheticDefaultImports: true,
    types: [],
    typeRoots: [path.join(trusted, "@types")],
    baseUrl: trusted,
    paths: {
      react: ["@types/react"],
      "react/*": ["@types/react/*"],
      "react-dom/*": ["@types/react-dom/*"],
      "*": ["*"],
    },
  };
  const selected = scripts.filter(
    (p) =>
      /\.[cm]?[jt]sx?$/i.test(p) &&
      !/(^|\/)(e2e|tests?|__tests__)\//i.test(rel(p)) &&
      !/\.d\.[cm]?ts$/i.test(p) &&
      !/\.(config|test|spec)\.[cm]?[jt]sx?$/i.test(p),
  );
  if (!selected.length) {
    result.complete = false;
    return;
  }
  const allowed = new Set(scripts.map((p) => path.resolve(p)));
  const host = ts.createCompilerHost(options);
  function readable(p) {
    p = path.resolve(p);
    return (
      allowed.has(p) ||
      (p.startsWith(trusted + path.sep) &&
        (/\.d\.[cm]?ts$/.test(p) || path.basename(p) === "package.json"))
    );
  }
  host.readFile = (p) => (readable(p) ? ts.sys.readFile(p) : undefined);
  host.fileExists = (p) => readable(p) && ts.sys.fileExists(p);
  const program = ts.createProgram(selected, options, host);
  result.checked = selected
    .filter((file) => {
      const source = program.getSourceFile(file);
      if (
        !source ||
        source.checkJsDirective?.enabled === false ||
        source.commentDirectives?.length
      ) {
        result.complete = false;
        return false;
      }
      return true;
    })
    .map(rel);
  const diag = ts.getPreEmitDiagnostics(program);
  for (const d of diag.slice(0, 50)) {
    if (!d.file || !allowed.has(path.resolve(d.file.fileName))) {
      result.complete = false;
      continue;
    }
    const pos = d.file.getLineAndCharacterOfPosition(d.start ?? 0);
    result.diagnostics.push({
      path: rel(d.file.fileName),
      line: pos.line + 1,
      code: d.code,
    });
    if ([2307, 2688, 7016, 2792, 2580, 2875, 6053].includes(d.code))
      result.complete = false;
  }
  if (diag.length > 50) result.complete = false;
  result.cases["TypeScript compiler"] = diag.length ? "failed" : "passed";
}
async function tests() {
  const files = scripts.filter((p) => /\.(test|spec)\.[cm]?[jt]s$/i.test(p));
  if (!files.length || files.length > 80) {
    result.complete = false;
    return;
  }
  // Each file runs in a child process. Only node:test cases count, never a
  // script that happens to exit zero without registering tests.
  const stream = run({
    files,
    concurrency: 1,
    timeout: 10000,
    isolation: "process",
  });
  const seen = new Set(),
    parents = [];
  for await (const { type, data } of stream) {
    if (type === "test:start") parents[data.nesting] = data.name;
    if (!["test:pass", "test:fail"].includes(type)) continue;
    if (data.details?.type === "suite") {
      if (
        type === "test:fail" &&
        data.details?.error?.failureType !== "subtestsFailed"
      )
        result.complete = false;
      continue;
    }
    const file = files.find((p) => p === data.file || rel(p) === data.file);
    if (
      !file ||
      !data.line ||
      (data.line === 1 && [file, rel(file)].includes(data.name))
    ) {
      result.complete = false;
      continue;
    }
    const label = createHash("sha256")
      .update(
        JSON.stringify([
          rel(file),
          ...parents.slice(0, data.nesting),
          data.name,
        ]),
      )
      .digest("hex");
    const id = "Node · " + rel(file) + " · " + label.slice(0, 16);
    if (result.cases[id] || Object.keys(result.cases).length >= 500) {
      result.complete = false;
      continue;
    }
    result.cases[id] =
      data.skip || data.todo
        ? "skipped"
        : type === "test:pass"
          ? "passed"
          : "failed";
    if (!data.skip && !data.todo) seen.add(file);
  }
  if (seen.size !== files.length) result.complete = false;
}
async function main() {
  const mode = process.argv[2];
  if (["types", "both"].includes(mode)) compile();
  if (["tests", "both"].includes(mode)) await tests();
  process.stdout.write(JSON.stringify(result));
}
main().catch(() => {
  process.exitCode = 2;
});
