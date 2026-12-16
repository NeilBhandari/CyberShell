"""Build a source + UI ZIP exclusively from the current Git commit."""

import argparse
import io
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def package(destination):
    source = subprocess.check_output(
        ["git", "archive", "--format=zip", "HEAD"], cwd=ROOT
    )
    with (
        tempfile.TemporaryDirectory() as folder,
        zipfile.ZipFile(io.BytesIO(source)) as archive,
    ):
        root = Path(folder)
        archive.extractall(root)
        subprocess.run(
            [sys.executable, "-c", "from start import build_web; build_web()"],
            cwd=root,
            check=True,
        )
        with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as result:
            for item in archive.infolist():
                if not item.is_dir():
                    result.writestr("CyberShell/" + item.filename, archive.read(item))
            for path in sorted((root / "web/dist").rglob("*")):
                if path.is_file():
                    result.write(
                        path, "CyberShell/" + path.relative_to(root).as_posix()
                    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("destination", type=Path)
    args = cli.parse_args()
    if args.destination.suffix.lower() != ".zip":
        cli.error("Choose a .zip file.")
    # Write to a sibling first so an interrupted build cannot replace a working release.
    with tempfile.TemporaryDirectory(dir=args.destination.parent) as folder:
        output = Path(folder) / "CyberShell.zip"
        package(output)
        output.replace(args.destination)
    print(args.destination.resolve())
