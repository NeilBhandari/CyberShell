"""Local, non-executing checks. No project plugins or runtime grammar downloads."""

import re
import warnings
from pathlib import Path

from tree_sitter_language_pack import get_parser

from . import code_checks, rules, sql_checks

# Grammar names are deliberately explicit. Never accept a parser name from a repository.
MAPPING = """
javascript JavaScript js jsx mjs cjs
typescript TypeScript ts mts cts
tsx TypeScript tsx
html HTML html htm
css CSS css
scss SCSS scss
vue Vue vue
svelte Svelte svelte
astro Astro astro
bash Shell sh bash
fish Fish fish
powershell PowerShell ps1 psm1 psd1
go Go go
rust Rust rs
java Java java
csharp C# cs
ruby Ruby rb
toml TOML toml
yaml YAML yaml yml
cpp C++ cpp cc cxx hpp hxx hh
c C c h
php PHP php
swift Swift swift
kotlin Kotlin kt kts
lua Lua lua
luau Luau luau
dart Dart dart
scala Scala scala
sql SQL sql ddl dml pgsql psql mysql tsql
xml XML xml xsd xsl svg csproj fsproj vbproj
graphql GraphQL gql graphql
proto Protobuf proto
hcl HCL hcl tf
zig Zig zig
elixir Elixir ex exs
erlang Erlang erl hrl
haskell Haskell hs
ocaml OCaml ml
fsharp F# fs fsx
r R r
julia Julia jl
perl Perl pl pm
clojure Clojure clj cljs cljc
groovy Groovy groovy gradle
gdscript GDScript gd
glsl GLSL glsl vert frag
solidity Solidity sol
prisma Prisma prisma
nix Nix nix
cmake CMake cmake
cuda CUDA cu cuh
matlab MATLAB m
pascal Pascal pas
d D d
vhdl VHDL vhd vhdl
verilog Verilog v sv
bicep Bicep bicep
"""
TYPES = {".py": "Python", ".pyi": "Python", ".json": "JSON", ".md": "Markdown"}
GRAMMARS = {}
for row in MAPPING.strip().splitlines():
    grammar, label, *extensions = row.split()
    for ext in extensions:
        TYPES["." + ext] = label
        GRAMMARS["." + ext] = grammar
NAMES = {
    "Dockerfile": ("dockerfile", "Dockerfile"),
    "Containerfile": ("dockerfile", "Dockerfile"),
    "Makefile": ("make", "Makefile"),
    "CMakeLists.txt": ("cmake", "CMake"),
    "go.mod": ("gomod", "Go module"),
    "Gemfile": ("ruby", "Ruby"),
    "Rakefile": ("ruby", "Ruby"),
    "Jenkinsfile": ("groovy", "Groovy"),
}
SCRIPT = code_checks.SCRIPT
VERSION = "v5.1"


def language(path):
    file = Path(path)
    return (
        NAMES[file.name][1]
        if file.name in NAMES
        else TYPES.get(file.suffix.lower(), "Manifest")
    )


def parser_for(path):
    file = Path(path)
    return (
        NAMES[file.name][0] if file.name in NAMES else GRAMMARS.get(file.suffix.lower())
    )


def rule_menu(paths):
    groups = {}
    for path in sorted(paths):
        name = language(path)
        groups.setdefault(name, []).append(path)
    return {
        name: {"paths": group, "rules": [r.title for r in rules.CHECKS.get(name, ())]}
        for name, group in sorted(groups.items())
    }


def coverage(path):
    grammar = parser_for(path)
    if grammar == "sql":
        label = sql_checks.LABELS[sql_checks.dialect(path)]
        return label + " syntax + NULL handling + row filters + masking"
    if grammar in SCRIPT:
        return (
            language(path)
            + " syntax + object keys + comparisons + callbacks + sorting + masking"
        )
    if grammar in code_checks.SUPPORTED:
        return (
            language(path)
            + " syntax + conditionals + arithmetic"
            + (" + strings and decimals" if grammar == "java" else "")
            + " + masking"
        )
    if language(path) in ("JSON", "YAML"):
        return language(path) + " syntax + object keys + masking"
    if parser_for(path) in {"html", "vue", "svelte", "astro"}:
        return (
            language(path) + " markup + supported inline scripts and styles + masking"
        )
    if grammar:
        return language(path) + " syntax + masking"
    if language(path) == "Python":
        extra = " + control flow + imported calls" if path.endswith(".py") else ""
        return (
            "Python syntax + dictionary keys + mutable defaults" + extra + " + masking"
        )
    return (
        "Requirements + masking"
        if Path(path).name == "requirements.txt"
        else "Masking only"
    )


SUPPRESSION = re.compile(r"@ts-(?:nocheck|ignore|expect-error)\b", re.IGNORECASE)


def suppresses_checks(path, replacement):
    return parser_for(path) in (SCRIPT | {"html", "vue", "svelte", "astro"}) and bool(
        SUPPRESSION.search(replacement)
    )


def incomplete(items):
    if any(i["title"] == "SQL syntax error" for i in items):
        return "SQL checks incomplete · review syntax or dialect"
    return "Parser unavailable · masking only"


def nodes(root):
    cursor = root.walk()
    while True:
        yield cursor.node
        if not cursor.goto_first_child():
            while not cursor.goto_next_sibling():
                if not cursor.goto_parent():
                    return


class ParserFailure(ValueError):
    pass


def check(path, source, add, comparison=False):
    try:
        _parse(path, source, add, comparison)
    except (
        ImportError,
        LookupError,
        RuntimeError,
        ValueError,
        OverflowError,
        OSError,
    ) as exc:
        raise ParserFailure("Could not complete the local parser.") from exc


def _parse(path, source, add, comparison=False):
    grammar = parser_for(path)
    if language(path) == "JSON":
        grammar = "json"
    if not grammar:
        return
    if grammar == "sql":
        sql_checks.check(path, source, add)
        return
    data = source.encode()
    parser = get_parser(grammar)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        parser.timeout_micros = 400_000
    root = parser.parse(data).root_node
    if root.has_error and Path(path).suffix.lower() == ".h":
        alt = get_parser("cpp")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            alt.timeout_micros = 400_000
        alternative = alt.parse(data).root_node
        if not alternative.has_error:
            grammar, root = "cpp", alternative
    if root.has_error and grammar in ("tsx", "typescript") and "import(" in source:
        # TS supports import("module").Name in type position. The bundled
        # parser misreads it in generic calls. Recheck with just that type normalized.
        adapted = re.sub(rb"""\bimport\((["'])[^"'\n]+\1\)\.(\w+)""", rb"\2", data)
        if adapted != data:
            root = parser.parse(adapted).root_node
        data = adapted
    if root.has_error and grammar == "json":
        return
    if root.has_error:
        error = next((n for n in nodes(root) if n.is_error or n.is_missing), root)
        line = min(error.start_point.row + 1, max(1, len(source.splitlines())))
        add(
            line,
            language(path) + " syntax error",
            "QA",
            "High",
            f"The {language(path)} parser could not read this region (column {error.start_point.column + 1}).",
            "A syntax error can prevent a build or change how a file is read.",
            "Check this line and the one before it. Confirm the dialect with the project’s compiler.",
        )
        return
    if grammar in {"html", "vue", "svelte", "astro"}:
        embedded(root, data, add, comparison)
        return
    if grammar not in code_checks.SUPPORTED and grammar not in {"json", "yaml"}:
        return
    for obj in nodes(root):
        if grammar in code_checks.SUPPORTED:
            rule = code_checks.check(grammar, obj)
            if rule:
                rule.report(
                    add, obj.start_point.row + 1, code_checks.context(obj, comparison)
                )
            if grammar not in SCRIPT:
                continue
        if obj.type not in {"object", "block_mapping", "flow_mapping"}:
            continue
        seen = set()
        for item in obj.named_children:
            if item.type not in {"pair", "block_mapping_pair", "flow_pair"}:
                continue
            field = item.child_by_field_name("key")
            if not field or field.type not in {
                "flow_node",
                "property_identifier",
                "string",
                "number",
            }:
                continue
            raw = data[field.start_byte : field.end_byte]
            if b"\\" in raw:
                continue
            if grammar == "yaml" and not re.fullmatch(
                rb"[a-zA-Z_][a-zA-Z_0-9.-]*", raw
            ):
                continue
            key = raw[1:-1] if field.type == "string" else raw
            if field.type == "number" and not re.fullmatch(rb"(0|[1-9]\d{0,14})", raw):
                continue
            if key in seen:
                add(
                    field.start_point.row + 1,
                    "Duplicate object key",
                    "QA",
                    "Medium",
                    "The same literal key appears twice in this object.",
                    "A later value can silently replace the earlier one.",
                    "Confirm the intended value and keep a single entry.",
                )
            seen.add(key)


def embedded(root, data, add, comparison=False):
    """Use parser-delimited blocks, never execute script bodies or fetch src links."""
    for node in nodes(root):
        if node.type != "raw_text" or not node.parent:
            continue
        parent = node.parent
        if parent.type not in ("script_element", "style_element"):
            continue
        attrs = data[parent.start_byte : node.start_byte].lower()
        if re.search(rb"\s+src\s*=", attrs):
            continue
        match = re.search(rb"""\s+(?:lang|type)\s*=\s*['"]?([\w+./-]+)""", attrs)
        selected = match[1] if match else b""
        ext = (
            {
                b"": "js",
                b"module": "js",
                b"js": "js",
                b"jsx": "jsx",
                b"javascript": "js",
                b"application/javascript": "js",
                b"text/javascript": "js",
                b"ts": "ts",
                b"tsx": "tsx",
                b"typescript": "ts",
                b"text/typescript": "ts",
            }
            if parent.type == "script_element"
            else {b"": "css", b"css": "css", b"text/css": "css", b"scss": "scss"}
        ).get(selected)
        if ext:

            def at_line(line, *details, offset=node.start_point.row):
                add(line + offset, *details)

            _parse(
                "inline." + ext,
                data[node.start_byte : node.end_byte].decode(),
                at_line,
                comparison,
            )
