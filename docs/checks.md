# What CyberShell checks

Start with **Quick** when you want a local pass. It reads eligible files, runs the checks below and masks possible secrets. The installed grammar pack works offline. The app does not install packages or execute the project during these checks. Review **File coverage** on the completed audit to tell which files were parsed, carried over or only masked.

## Local rules

- Python and Python stubs are parsed and compiled in memory by the installed interpreter. No project modules are loaded or executed. The compiler can reject a parsed tree, for example when an argument name appears twice. These checks cover syntax, duplicate literal dictionary keys and mutable defaults. The requirements check covers simple Python requirements.
- JSON uses the standard decoder plus a duplicate-key check. JavaScript, TypeScript and YAML also flag repeated simple literal keys. Computed keys, escapes, merges, YAML aliases and schema rules need a closer look.
- Tree-sitter reports the first region it cannot parse in each block. A parser warning is a lead. Dialects, macros, language versions and incomplete files can confuse it. For example, `.h` uses a C++ fallback, and `.m` is treated as MATLAB.
- HTML, Astro, Vue and Svelte also check supported inline script and style bodies. External links are never fetched. Template expressions, framework compilation and unsupported block types are outside the check.
- A file that times out during syntax analysis gets a coverage warning. A partial check cannot clear a proposed patch. Markdown gets masking and is eligible for optional AI review.
- If a GitHub project predates these checks, reimport its URL to refresh the stored snapshot. Save any pending copy first.

## Checks beyond syntax

In **New audit → Review scope**, pick a language to preview its files and rules. The filter only changes the preview. File coverage shows the checks that ran. These local rules also feed the PR comparison, command-line check and post-fix review.

- **Python** also follows assignments, aliases, simple branches, short-circuit conditions and early returns in `.py` files. It flags a known `None` value used as an object, number plus string, out-of-range literal indexes on tuples and strings, and division or remainder by a known zero. It checks arguments against unambiguous functions directly imported from eligible files. This includes positional-only and keyword-only parameters and defaults. Decorators, dynamic imports, re-exports, unpacked arguments, generators, exception paths and loops can defeat these checks. Stubs receive the syntax and basic AST checks. When two calls refer to the same imported function, a successful check of one cannot verify the other. A drop in coverage or a newly unverified argument pattern can make a comparison inconclusive, mark an audit partial and prevent patch approval. Removing a call altogether or correcting it with a checkable argument list is still allowed.
- **Java** flags reference comparisons against string literals, calls to `equals(null)` and floating-point inputs to `BigDecimal`. Java, C, C++ and C# also check for an empty `if` followed by a semicolon, integer literal division or remainder by zero, and a fractional result lost before assignment to a floating-point type.
- **JavaScript and TypeScript** check comparisons against `NaN`, impossible `typeof` tests, strict comparisons with fresh arrays or objects, empty conditionals, async callbacks in `forEach`, async Promise executors, `map(parseInt)` and numeric array literals whose default sort differs from numeric order. The same checks apply to supported embedded script blocks. Built-in names may be shadowed and custom collections may behave differently.
- **SQL** checks equality and inequality predicates against `NULL`, literal `NULL` in a `NOT IN` list, `COUNT(NULL)` and potentially unrestricted `UPDATE` and `DELETE`. A filter inside a subquery does not limit the outer write. A missing outer filter is High severity and requires review. Presence of a filter alone cannot prove the intended rows are selected.

For Java, a method like `double price(int cents) { return cents / 100; }` drops the fractional part before returning. With 199 cents this produces 1.0. Divide by `100.0` to get 1.99. Casting the quotient to double is too late. Quick recognizes simple literals, explicit parameters, enclosing local declarations and some same-class fields or zero-argument methods. It checks arithmetic expressions, direct floating-point initializers, assignments, returns and casts. It can miss inferred or inherited types, boxed values, library methods and indirect conversions. Confirm whether rounding down is intentional.

### SQL dialects

Plain `.sql`, `.ddl` and `.dml` files use SQLGlot’s general parser. An extra filename suffix selects a dialect, so `orders.postgres.sql` and `orders.tsql.sql` can coexist in one project. SQL text never goes to a database.

| Engine | Filename endings |
| --- | --- |
| PostgreSQL | `.postgres.sql`, `.postgresql.sql`, `.pgsql.sql`, `.psql.sql`, `.pgsql`, `.psql` |
| SQL Server | `.tsql.sql`, `.mssql.sql`, `.tsql` |
| MySQL | `.mysql.sql`, `.mysql` |
| SQLite | `.sqlite.sql` |
| Oracle, BigQuery, Snowflake, DuckDB | `.oracle.sql`, `.bigquery.sql`, `.snowflake.sql`, `.duckdb.sql` |

Separate statements with semicolons. SQL Server also supports standalone `GO` lines. If a statement cannot be parsed, the audit marks SQL coverage incomplete and keeps observations from other tokenized statements. Broken quoting can prevent tokenization of the whole file. Templates, dynamic SQL, stored procedures and client-specific commands need separate review. Use the actual database’s tooling for schema, permissions and query plans.

## File types

| Language or format | Extensions | Bundled grammar |
| --- | --- | --- |
| Astro | `.astro` | `astro` |
| Bicep | `.bicep` | `bicep` |
| C | `.c`, `.h` | `c` |
| C# | `.cs` | `csharp` |
| C++ | `.cpp`, `.cc`, `.cxx`, `.hpp`, `.hxx`, `.hh` | `cpp` |
| Clojure | `.clj`, `.cljs`, `.cljc` | `clojure` |
| CMake | `.cmake` | `cmake` |
| CSS | `.css` | `css` |
| CUDA | `.cu`, `.cuh` | `cuda` |
| D | `.d` | `d` |
| Dart | `.dart` | `dart` |
| Elixir | `.ex`, `.exs` | `elixir` |
| Erlang | `.erl`, `.hrl` | `erlang` |
| F# | `.fs`, `.fsx` | `fsharp` |
| Fish | `.fish` | `fish` |
| GDScript | `.gd` | `gdscript` |
| GLSL | `.glsl`, `.vert`, `.frag` | `glsl` |
| Go | `.go` | `go` |
| GraphQL | `.gql`, `.graphql` | `graphql` |
| Groovy | `.groovy`, `.gradle` | `groovy` |
| Haskell | `.hs` | `haskell` |
| HCL | `.hcl`, `.tf` | `hcl` |
| HTML | `.html`, `.htm` | `html` |
| Java | `.java` | `java` |
| JavaScript | `.js`, `.jsx`, `.mjs`, `.cjs` | `javascript` |
| Julia | `.jl` | `julia` |
| Kotlin | `.kt`, `.kts` | `kotlin` |
| Lua | `.lua` | `lua` |
| Luau | `.luau` | `luau` |
| MATLAB | `.m` | `matlab` |
| Nix | `.nix` | `nix` |
| OCaml | `.ml` | `ocaml` |
| Pascal | `.pas` | `pascal` |
| Perl | `.pl`, `.pm` | `perl` |
| PHP | `.php` | `php` |
| PowerShell | `.ps1`, `.psm1`, `.psd1` | `powershell` |
| Prisma | `.prisma` | `prisma` |
| Protobuf | `.proto` | `proto` |
| R | `.r` | `r` |
| Ruby | `.rb` | `ruby` |
| Rust | `.rs` | `rust` |
| Scala | `.scala` | `scala` |
| SCSS | `.scss` | `scss` |
| Shell | `.sh`, `.bash` | `bash` |
| Solidity | `.sol` | `solidity` |
| SQL | `.sql`, `.ddl`, `.dml`, `.pgsql`, `.psql`, `.mysql`, `.tsql` | SQLGlot |
| Svelte | `.svelte` | `svelte` |
| Swift | `.swift` | `swift` |
| TOML | `.toml` | `toml` |
| TypeScript | `.ts`, `.mts`, `.cts` | `typescript` |
| TypeScript | `.tsx` | `tsx` |
| Verilog | `.v`, `.sv` | `verilog` |
| VHDL | `.vhd`, `.vhdl` | `vhdl` |
| Vue | `.vue` | `vue` |
| XML | `.xml`, `.xsd`, `.xsl`, `.svg`, `.csproj`, `.fsproj`, `.vbproj` | `xml` |
| YAML | `.yaml`, `.yml` | `yaml` |
| Zig | `.zig` | `zig` |
| Container recipes | `Dockerfile`, `Containerfile` | `dockerfile` |
| Make | `Makefile` | `make` |
| CMake | `CMakeLists.txt` | `cmake` |
| Go module | `go.mod` | `gomod` |
| Ruby | `Gemfile`, `Rakefile` | `ruby` |
| Groovy | `Jenkinsfile` | `groovy` |

## Docker in WSL

If you run CyberShell from Windows and use Docker inside WSL, check your distribution from PowerShell first.

```powershell
wsl.exe --list --verbose
wsl.exe --distribution Ubuntu --exec docker version
```

Use the actual distribution name in place of `Ubuntu`. A working engine reports both Client and Server. Build the images you want **inside that distribution** from the root of your trusted CyberShell checkout. Then start the Windows app with `.\start.ps1 -DockerWsl Ubuntu`. For a manual launch set `$env:CYBERSHELL_DOCKER_WSL = "Ubuntu"` in PowerShell before starting the server. If both CyberShell and Docker run under Linux, use the normal Linux instructions.

Open **Settings → Docker runners** to see the selected environment, engine status and available images. The app uses that environment for detection, runs and cancellation. It never switches distributions automatically or installs Docker. Ensure the Docker context in that environment is local and trusted.

## Optional runners

If you use [Docker Desktop on Windows](https://docs.docker.com/desktop/setup/install/windows-install/), start the Linux engine first. CyberShell looks for the Docker CLI on PATH and in the standard per-user and all-users installation folders. An explicit WSL selection takes precedence. Select a trusted local Docker context. Remote and TCP endpoints are refused.

To build and verify all three images, activate the Python environment with the project requirements installed. From the root of your trusted CyberShell checkout run

```bash
python -m cybershell.setup_runners
```

This command sends only each recipe and the files it needs to the builder. The build can download base images and dependencies. It replaces the three local CyberShell image tags and runs the fixed Python, Java and web integration tests. No imported repository is involved. For Windows with Docker inside Ubuntu, set `$env:CYBERSHELL_DOCKER_WSL = "Ubuntu"` in the same PowerShell session first.

To build individual images, choose the commands you need.

```bash
docker build -t cybershell-py:2 runner
docker build -t cybershell-java:1 runner/java
docker build -t cybershell-web:2 -f runner/web/Dockerfile .
```

Refresh Settings and open **New audit**. Select the checks you need. The app never runs uploaded code on the host. Containers still share a kernel. See the [threat model](../SECURITY.md).

**Java compiler** uses javac with Java 21 language and API settings. The runner compiles eligible application sources together with an empty dependency path. It skips common test folders, test class suffixes and generated folders. It disables annotation processing and never invokes Maven, Gradle or application classes. Missing third-party packages and incomplete diagnostics can produce an inconclusive result. You’ll see the diagnostic code, path and line in Findings.

**JavaScript and TypeScript** use the TypeScript compiler to check JS, JSX, TS and TSX including JSDoc annotations with a fixed strict ES2022 profile, React JSX, and the image’s bundled declarations. It skips test, config and declaration-only entry points. It does not load a project’s plugins, settings or dependencies. Missing declarations, masked inputs, compiler suppression directives and missing evidence can produce an inconclusive result. Errors link back to source by file, line and TypeScript code. A clean result covers these settings only.

**Node project tests** runs `node:test` files ending in `.test` or `.spec` plus `.js`, `.mjs`, `.cjs`, `.ts`, `.mts` or `.cts`. Use explicit imports and TypeScript that Node can strip. The image does not install packages from the project. Test identities include the path, parent suites and case name. Empty suites, only-skipped files and lost cases cannot prove that a fix worked. Jest, Vitest and Playwright projects still need their own test environments.

**pytest** includes eligible Python source and the saved tests you select. Masked Python files prevent the suite from running. The bundled orbit-api sample contains a masked file, so use the setup command above for a live check. Standard and Deep audits have a separate option to run newly generated pytest code before you see it. That option starts off and resets when you change repositories or modes. You can still review a draft and save it for a future run. A fix repeats the same authorized suite. Saved files have separate names and never enter the selected repository. Approval covers the full displayed file. Input and expected result are human notes. A prior failing baseline is labeled separately from unverified code. Reruns check recorded case identities, including parameter hashes. Backup the database if you want to preserve these records.

## CI

Use the CLI from a trusted CyberShell installation. Pass absolute paths to two existing checkouts, with the common ancestor as the base. Choose an unused output path. The command reads working files and honors the same ignore rules as the app.

```bash
python -m cybershell.ci /work/proposed --base /work/base --output /work/evidence.zip
```

The default threshold is High. Use `--fail-on medium` to include Medium findings, or choose Low, High or Critical. This option is independent of the desktop preference in **Settings → Pull request checks**. Without `--base`, every finding at or above the threshold counts. With a base, only new ones block the comparison. A known blocking finding takes precedence over an incomplete scan. A pass can still carry warnings. The CLI and evidence ZIP record the threshold and counts. Exit codes are 0 for passed, 1 for blocked, and 2 for inconclusive or invalid input. A lost path, additional skipped files, incomplete checks or no changed file with a substantive check can prevent a pass. Compare the skipped counts and review file scope before relying on the result. The CLI never runs project tests or calls a model. A completed comparison produces `report.md` and `evidence.json` in the ZIP. Invalid paths or unreadable inputs can stop before export.

**Repositories → Review a PR** uses this same comparison on public, open GitHub pull requests within the archive and API limits. It fetches the common ancestor and proposed commit by SHA. A result stays available in memory for up to 20 minutes and at most four previews are kept. Download the ZIP before posting. Posting requires a second action and consumes the preview. This review never merges a branch or changes repository protection settings.
