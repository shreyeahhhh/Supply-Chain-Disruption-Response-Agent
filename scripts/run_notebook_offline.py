"""Execute a code-only training notebook and save its outputs without Jupyter.

The runner deliberately provides no network integration. It executes code cells in a
single Python process, streams their output to the terminal, and writes standard
notebook stream/error outputs back after every cell so an interrupted run remains
inspectable.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import traceback
from pathlib import Path
from typing import TextIO


class _Tee(io.TextIOBase):
    """Mirror writes to the console and an in-memory notebook output buffer."""

    def __init__(self, console: TextIO) -> None:
        self.console = console
        self.buffer = io.StringIO()

    def write(self, text: str) -> int:
        self.console.write(text)
        self.console.flush()
        return self.buffer.write(text)

    def flush(self) -> None:
        self.console.flush()

    def value(self) -> str:
        return self.buffer.getvalue()


def _stream_output(name: str, value: str) -> dict[str, object] | None:
    if not value:
        return None
    return {"name": name, "output_type": "stream", "text": value.splitlines(True)}


def _save(notebook_path: Path, notebook: dict[str, object]) -> None:
    notebook_path.write_text(
        json.dumps(notebook, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def execute(notebook_path: Path) -> None:
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    namespace: dict[str, object] = {
        "__name__": "__main__",
        "__file__": str(notebook_path),
    }
    execution_count = 0

    for cell_number, cell in enumerate(notebook["cells"], start=1):
        if cell.get("cell_type") != "code":
            continue

        execution_count += 1
        cell["execution_count"] = execution_count
        cell["outputs"] = []
        source = "".join(cell.get("source", []))
        print(f"\n=== Running code cell {cell_number} ({execution_count}) ===")

        stdout = _Tee(sys.stdout)
        stderr = _Tee(sys.stderr)
        try:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                exec(compile(source, f"{notebook_path}#cell-{cell_number}", "exec"), namespace)
        except BaseException as error:
            for name, captured in (("stdout", stdout.value()), ("stderr", stderr.value())):
                output = _stream_output(name, captured)
                if output:
                    cell["outputs"].append(output)
            cell["outputs"].append(
                {
                    "ename": type(error).__name__,
                    "evalue": str(error),
                    "output_type": "error",
                    "traceback": traceback.format_exc().splitlines(),
                }
            )
            _save(notebook_path, notebook)
            raise
        else:
            for name, captured in (("stdout", stdout.value()), ("stderr", stderr.value())):
                output = _stream_output(name, captured)
                if output:
                    cell["outputs"].append(output)
            _save(notebook_path, notebook)

    print(f"\nSaved {execution_count} executed code cells to {notebook_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notebook", type=Path)
    args = parser.parse_args()
    execute(args.notebook.resolve())


if __name__ == "__main__":
    main()
