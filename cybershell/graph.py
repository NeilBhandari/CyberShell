"""File relationships within a filtered snapshot. No package or filesystem lookups."""

import ast
import posixpath
import time
import warnings
from collections import defaultdict

from . import languages

MAX_LINKS = 5000
WEB_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".json")


def python_links(path, source, files):
    def module(name):
        choices = [p for p in (name + ".py", name + "/__init__.py") if p in files]
        return choices[0] if len(choices) == 1 else None

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for item in node.names:
                yield module(item.name.replace(".", "/")), node.lineno
        elif isinstance(node, ast.ImportFrom):
            prefix = path.split("/")[:-1]
            if node.level > len(prefix):
                continue
            parts = prefix[: len(prefix) - node.level + 1] if node.level else []
            if node.module:
                parts.extend(node.module.split("."))
                yield module("/".join(parts)), node.lineno
            for item in node.names:
                yield module("/".join([*parts, item.name])), node.lineno


def web_links(path, root, files):
    for node in languages.nodes(root):
        literal = None
        if node.type in ("import_statement", "export_statement"):
            literal = node.child_by_field_name("source")
        elif node.type == "call_expression":
            fn = node.child_by_field_name("function")
            args = node.child_by_field_name("arguments")
            if (
                fn
                and fn.text in (b"require", b"import")
                and args
                and args.named_child_count == 1
            ):
                literal = args.named_child(0)
        if literal is None or literal.type != "string":
            continue
        name = literal.text[1:-1].decode()
        if not name.startswith(("./", "../")):
            continue
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), name))
        if target == ".." or target.startswith("../"):
            continue
        if target not in files:
            choices = [target + ext for ext in WEB_SUFFIXES if target + ext in files]
            if not choices and target.endswith(".js"):
                choices = [
                    target[:-3] + ext
                    for ext in (".ts", ".tsx")
                    if target[:-3] + ext in files
                ]
            if not choices:
                choices = [
                    target + "/index" + ext
                    for ext in WEB_SUFFIXES
                    if target + "/index" + ext in files
                ]
            if len(choices) != 1:
                continue
            target = choices[0]
        yield target, node.start_point.row + 1


def build(files):
    """Keep disconnected files. Each ordered pair records its first import line."""
    deadline = time.monotonic() + 5
    edges = {}
    nodes = []
    packages = defaultdict(list)
    imports = []
    truncated = False

    def connect(src, dst, line):
        nonlocal truncated
        if dst and dst != src:
            pair = (src, dst)
            if pair not in edges and len(edges) >= MAX_LINKS:
                truncated = True
            else:
                edges[pair] = min(line, edges.get(pair, line))

    for path in sorted(files, key=str.casefold):
        source = files[path]
        grammar = languages.parser_for(path)
        row = dict(path=path, language=languages.language(path))
        nodes.append(row)
        if not path.endswith(".py") and grammar not in languages.SCRIPT | {"java"}:
            row["note"] = "Imports not analyzed for this file type."
            continue
        if truncated or time.monotonic() >= deadline:
            row["note"] = "Graph limit reached."
            truncated = True
            continue
        if "[REDACTED]" in source:
            row["note"] = "Masked lines omitted. Some imports may be missing."
            source = "\n".join(
                "" if line == "[REDACTED]" else line for line in source.split("\n")
            )
        try:
            if path.endswith(".py"):
                links = python_links(path, source, files)
            else:
                parser = languages.get_parser(grammar)
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", DeprecationWarning)
                    parser.timeout_micros = 400_000
                root = parser.parse(source.encode()).root_node
                if root.has_error:
                    row["note"] = "Incomplete syntax. Imports not analyzed."
                    continue
                if grammar == "java":
                    package = ""
                    for child in root.named_children:
                        if child.type == "package_declaration":
                            package = child.named_children[-1].text.decode() + "."
                        elif child.type == "import_declaration":
                            name = child.named_children[0].text.decode()
                            if any(
                                c.type == "static" for c in child.children
                            ) and not any(c.type == "asterisk" for c in child.children):
                                name = name.rpartition(".")[0]
                            imports.append((path, name, child.start_point.row + 1))
                    packages[package + posixpath.basename(path)[:-5]].append(path)
                    continue
                links = web_links(path, root, files)
            for target, line in links:
                connect(path, target, line)
                if truncated:
                    break
        except (
            SyntaxError,
            ValueError,
            RuntimeError,
            RecursionError,
            OverflowError,
            IndexError,
            LookupError,
        ):
            row["note"] = "Could not resolve imports for this file."
    # Do not guess between duplicate Java packages or incomplete package indexes.
    if not truncated:
        for path, name, line in imports:
            matches = packages.get(name, ())
            if len(matches) == 1:
                connect(path, matches[0], line)
    return dict(
        files=nodes,
        truncated=truncated,
        links=[
            dict(source=src, target=dst, line=line)
            for (src, dst), line in sorted(edges.items())
        ],
    )
