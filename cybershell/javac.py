"""Read the isolated compiler's path, line and diagnostic code protocol."""

import re

from .snapshot import digest


def result(output, exit_code, files):
    try:
        if exit_code or not output or len(output) > 400000:
            raise ValueError()
        rows = iter(output.decode().splitlines())
        tool, version, status = next(rows).split("\t")
        if (
            tool != "javac"
            or not re.fullmatch(r"2[1-9]", version)
            or status not in {"passed", "failed"}
        ):
            raise ValueError()
        checked = set()
        diagnostics = []
        complete = True
        for row in rows:
            if row == "incomplete":
                complete = False
                continue
            kind, path, *fields = row.split("\t")
            if path not in files or not path.endswith(".java"):
                raise ValueError()
            if kind == "input" and not fields and path not in checked:
                checked.add(path)
                continue
            if kind != "error" or len(fields) != 2 or path not in checked:
                raise ValueError()
            line, code = fields
            if (
                not re.fullmatch(r"compiler\.err\.[a-z0-9.]{1,100}", code)
                or not 1 <= int(line) <= files[path].count("\n") + 1
            ):
                raise ValueError()
            if code.startswith(
                (
                    "compiler.err.doesnt.exist",
                    "compiler.err.cant.resolve",
                    "compiler.err.cant.access",
                    "compiler.err.module.not.found",
                )
            ):
                complete = False
            if len(diagnostics) >= 50:
                complete = False
                break
            diagnostics.append(dict(path=path, line=int(line), code=code))
        if not checked or bool(diagnostics) != (status == "failed"):
            raise ValueError()
        notes = [f"javac {version} · Java 21 · {len(checked)} compiler inputs"]
        notes.extend(f"{d['path']}:{d['line']} · {d['code']}" for d in diagnostics)
        if not complete:
            notes.append(
                "Missing declarations or incomplete diagnostics. Confirm with the project's build."
            )
        label = "Java compiler"
        return dict(
            state=status.title() if complete else "Inconclusive",
            summary="\n".join(notes),
            versions={"javac": version},
            checked=sorted(checked),
            diagnostics=diagnostics,
            cases={digest(label): dict(name=label, outcome=status)},
            counts={status: 1},
        )
    except (StopIteration, ValueError, TypeError):
        return dict(
            state="Inconclusive",
            summary="No complete Java compiler evidence. Check the image and application sources.",
        )
