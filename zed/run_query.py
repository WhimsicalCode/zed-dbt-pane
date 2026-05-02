#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# ///
"""Run dbt-compiled SQL via `dbt show` and write a JSON results blob.

Reads SQL from $ZED_SELECTED_TEXT (falls back to stdin, then $ZED_FILE),
runs it via `dbt show --inline ... --output json --limit 20`, and writes the
result to local/zed_query_result.json. The Streamlit results pane
(zed/pane.py) auto-polls that file and renders updates live.

Status flow on the JSON file:
  loading -> success | error
  ('loading' is signaled by the file being absent — we delete on start)

dbt show handles auth/adapter/connection via the project's profiles.yml,
so this script is warehouse-agnostic — works on any backend dbt supports
(Postgres, Redshift, Snowflake, BigQuery, DuckDB, Databricks, ...).
"""

import contextlib
import datetime
import decimal
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

LIMIT_DEFAULT = 20


SCRIPT_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = SCRIPT_DIR.parent  # i.e. <workspace>/zed/.. == <workspace>/


def find_dbt_project_root() -> Path:
    """Locate the dbt project root.

    Order of preference:
      1. $ZED_DBT_PROJECT_DIR if set (install.sh sets this in tasks.json
         when the dbt project is in a subdirectory of the Zed workspace)
      2. Walk up from the script's installed location
      3. Walk up from $PWD
      4. Try one level down from the workspace root (covers the case where
         the user installed without setting $ZED_DBT_PROJECT_DIR but the
         dbt project sits as a child of the workspace)
    """
    if explicit := os.environ.get("ZED_DBT_PROJECT_DIR"):
        return Path(explicit).expanduser().resolve()

    candidates = [WORKSPACE_ROOT, Path.cwd()]
    for start in candidates:
        for parent in [start, *start.parents]:
            if (parent / "dbt_project.yml").is_file():
                return parent

    for child in WORKSPACE_ROOT.iterdir() if WORKSPACE_ROOT.is_dir() else []:
        if child.is_dir() and (child / "dbt_project.yml").is_file():
            return child.resolve()

    raise SystemExit(
        "could not find dbt_project.yml — set $ZED_DBT_PROJECT_DIR or run "
        "from inside a dbt project"
    )


PROJECT_ROOT = find_dbt_project_root()
RESULT_PATH = SCRIPT_DIR / "local" / "zed_query_result.json"


def resolve_dbt_command() -> list[str]:
    """Figure out how to invoke dbt in the user's environment.

    Tries (in order, local-first to avoid grabbing a PATH-level `dbt` that
    belongs to a different project's venv):

      1. $ZED_DBT_COMMAND override (escape hatch for non-standard setups)
      2. .venv/bin/dbt at the dbt project root
      3. .venv/bin/dbt at the Zed workspace root
      4. `uv run --project <root> dbt` if uv is installed and a
         pyproject.toml exists at the dbt project or workspace root
      5. `dbt` on PATH (last resort — only used when there's no local venv)
    """
    if explicit := os.environ.get("ZED_DBT_COMMAND"):
        return shlex.split(explicit)
    for root in (PROJECT_ROOT, WORKSPACE_ROOT):
        venv_dbt = root / ".venv" / "bin" / "dbt"
        if venv_dbt.is_file():
            return [str(venv_dbt)]
    if shutil.which("uv"):
        for root in (PROJECT_ROOT, WORKSPACE_ROOT):
            if (root / "pyproject.toml").is_file():
                return ["uv", "run", "--project", str(root), "dbt"]
    if shutil.which("dbt"):
        return ["dbt"]
    return ["dbt"]


DBT_CMD = resolve_dbt_command()


class QueryFailed(Exception):
    pass


# Braille 6-dot domino frames — looks like dots traveling around a small grid.
_SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]


@contextlib.contextmanager
def spinner(message: str):
    """Animate `<frame> <message>` on the controlling terminal while a block runs.

    Writes to /dev/tty so it bypasses any stderr redirect chain. No-op if
    /dev/tty isn't available (e.g. CI).
    """
    try:
        tty = open("/dev/tty", "w", buffering=1)
    except OSError:
        yield
        return

    stop = threading.Event()

    def loop():
        for frame in itertools.cycle(_SPINNER_FRAMES):
            if stop.is_set():
                return
            tty.write(f"\r{frame} {message}")
            tty.flush()
            stop.wait(0.1)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        tty.write("\r\033[K")
        tty.flush()
        tty.close()


def read_sql() -> str:
    selection = os.environ.get("ZED_SELECTED_TEXT", "").strip()
    if selection:
        return selection
    if not sys.stdin.isatty():
        piped = sys.stdin.read().strip()
        if piped:
            return piped
    zed_file = os.environ.get("ZED_FILE")
    if zed_file:
        return Path(zed_file).read_text().strip()
    return ""


# Jinja block: {{ ... }} or {% ... %}, possibly multi-line (DOTALL via the
# `(?s)` inline flag), non-greedy so adjacent blocks don't collapse.
_JINJA_BLOCK_RE = re.compile(r"(?s)\{\{.*?\}\}|\{%.*?%\}")


def is_select_only(sql: str) -> bool:
    """Reject non-SELECT SQL before sending to dbt show.

    Skips blank lines, SQL comments, and Jinja blocks (`{{ ... }}`,
    `{% ... %}`) when looking for the first keyword — so a model that
    starts with `{{ config(...) }}` or `{{ dev_materialization() }}`
    still passes through to its `select` / `with`.

    dbt show wraps queries for sampling, but defense in depth: refuse
    obviously destructive statements at the script layer.
    """
    cleaned = _JINJA_BLOCK_RE.sub("", sql)
    for line in cleaned.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        head = stripped.lower()
        return (
            head.startswith("select") or head.startswith("with") or head.startswith("(")
        )
    return False


_ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def _extract_json_block(stdout: str) -> dict:
    """Pull the first balanced JSON object out of dbt show's stdout.

    dbt prefixes log lines with timestamps and ANSI color codes; the actual
    `{"show": [...]}` payload starts at the first `{`.
    """
    cleaned = _ANSI_RE.sub("", stdout)
    idx = cleaned.find("{")
    if idx == -1:
        raise QueryFailed(f"no JSON found in dbt show output:\n{stdout}")
    try:
        obj, _ = json.JSONDecoder().raw_decode(cleaned[idx:])
    except json.JSONDecodeError as exc:
        raise QueryFailed(f"failed to parse dbt show JSON ({exc}):\n{stdout}") from exc
    return obj


def _read_compiled_inline_sql() -> str:
    """Pull the compiled SQL dbt show wrote to target/.

    dbt writes inline-query compilations to a path like:
        <project>/target/compiled/<dbt_project_name>/from remote system.sql/sql/inline_query
    The `<dbt_project_name>` segment depends on the project's `name:` in
    dbt_project.yml — we glob for it to avoid parsing the yml.
    Returns empty string if no inline_query file is found (e.g. older dbt
    versions or a custom target-path).
    """
    candidates = list(
        PROJECT_ROOT.glob("target/compiled/*/from remote system.sql/sql/inline_query")
    )
    if not candidates:
        return ""
    # Multiple matches can exist if old runs left stale files; pick the freshest.
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    try:
        return candidates[0].read_text().strip()
    except OSError:
        return ""


def run_dbt_show(sql: str) -> tuple[list[str], list[dict], str]:
    """Invoke `dbt show --inline ... --output json` and parse rows + compiled SQL."""
    cmd = [
        *DBT_CMD,
        "show",
        "--inline",
        sql,
        "--output",
        "json",
        "--limit",
        str(LIMIT_DEFAULT),
    ]
    result = subprocess.run(cmd, cwd=PROJECT_ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        msg = (result.stderr or "") + (result.stdout or "")
        raise QueryFailed(f"dbt show failed:\n{msg}")

    payload = _extract_json_block(result.stdout)
    rows = payload.get("show", [])
    columns = list(rows[0].keys()) if rows else []
    compiled = _read_compiled_inline_sql()
    return columns, rows, compiled


def _json_safe(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, datetime.timedelta):
        return str(value)
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return repr(bytes(value))
    return str(value)


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _atomic_write(payload: dict) -> None:
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = RESULT_PATH.with_suffix(RESULT_PATH.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, default=_json_safe))
    tmp.replace(RESULT_PATH)


def clear_result() -> None:
    """Delete the result file so the Streamlit pane shows a loading state."""
    RESULT_PATH.unlink(missing_ok=True)


def write_error(message: str, selection: str = "", compiled: str = "") -> None:
    _atomic_write(
        {
            "status": "error",
            "error": message,
            "selection": selection,
            "compiled": compiled,
            "timestamp": _now(),
        }
    )


def write_success(
    selection: str,
    compiled: str,
    columns: list[str],
    rows: list[dict],
    duration_seconds: float,
) -> None:
    rows_data = [{col: _json_safe(val) for col, val in row.items()} for row in rows]
    _atomic_write(
        {
            "status": "success",
            "selection": selection,
            "compiled": compiled,
            "columns": columns,
            "rows": rows_data,
            "row_count": len(rows_data),
            "duration_seconds": round(duration_seconds, 3),
            "timestamp": _now(),
        }
    )


def main() -> None:
    clear_result()

    # Any unexpected exception after clear_result() — including from read_sql()
    # (e.g. FileNotFoundError if $ZED_FILE was deleted) — would otherwise leave
    # the Streamlit pane stuck on a perpetual loading spinner. Catch broadly,
    # write an error JSON, then re-raise so the traceback still surfaces.
    selection = ""
    try:
        selection = read_sql()
        if not selection:
            write_error("no SQL to run (empty selection and no $ZED_FILE)")
            sys.stderr.write("no SQL to run\n")
            sys.exit(1)

        if not is_select_only(selection):
            write_error("refusing to run non-SELECT SQL", selection)
            sys.stderr.write("refusing to run non-SELECT SQL\n")
            sys.exit(1)

        started = time.perf_counter()
        try:
            with spinner("running"):
                columns, rows, compiled = run_dbt_show(selection)
        except QueryFailed as exc:
            write_error(str(exc), selection)
            sys.stderr.write(f"{exc}\n")
            sys.exit(1)
        duration = time.perf_counter() - started

        write_success(selection, compiled, columns, rows, duration)
        rel = (
            RESULT_PATH.relative_to(WORKSPACE_ROOT)
            if RESULT_PATH.is_relative_to(WORKSPACE_ROOT)
            else RESULT_PATH
        )
        print(f"wrote {len(rows)} rows to {rel} in {duration:.2f}s")
    except Exception as exc:
        write_error(f"unexpected error: {type(exc).__name__}: {exc}", selection)
        raise


if __name__ == "__main__":
    main()
