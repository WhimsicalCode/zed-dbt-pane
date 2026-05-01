# zed/

A `cmd-enter` dbt query runner with an interactive Streamlit results pane,
installed via [zed-dbt-pane](https://github.com/WhimsicalCode/zed-dbt-pane).

## How does it work?

[<img width="1764" height="955" alt="zed-dbt-pane@2x" src="https://github.com/user-attachments/assets/55bf5dc4-272e-4cd7-bb83-d484eb39c088" />](https://whimsical.com/whimsical/zed-dbt-pane-2dfChKVpiZJx7s5uRJgedJ)

## Contents

- `run_query.py` — invoked by `cmd-enter`. Reads selected SQL, runs it
  via `dbt show --inline ... --output json`, writes results to
  `local/zed_query_result.json` (with `success` / `error` status; the
  loading state is signaled by deleting the file).
- `pane.py` — Streamlit app that polls that JSON file once per second
  and renders an interactive table (`st.dataframe`).
- `dbt_pane.sh` — launches the Streamlit pane on `localhost:8501`,
  opens it in your default browser. Run once per session.
- (Project-local Zed config lives at the repo root in `.zed/`, where Zed
  expects it — `tasks.json` defines the `cmd-enter` task.)

## Optional companion: hover + cmd-click on `ref()`

This package focuses on running queries and rendering results. For
LSP-based navigation (hover info, cmd-click on `{{ ref('foo') }}`),
install the [`kylejbrk/zed-dbt`](https://github.com/kylejbrk/zed-dbt)
extension separately:

```bash
git clone https://github.com/kylejbrk/zed-dbt.git ~/zed-dbt
# In Zed: cmd-shift-p -> "zed: install dev extension" -> pick ~/zed-dbt
```

When `zed-dbt` lands in the Zed extension marketplace, install from there
instead.

## Per-session: launch the results pane

Once per session, in any terminal:

```bash
bash zed/dbt_pane.sh
```

This:
1. Starts a Streamlit server on `localhost:8501` (using
   `uv run --with streamlit`).
2. Opens your default browser to that URL after ~2s.
3. Auto-reloads the page whenever `pane.py` changes (so you can
   customize the layout in real time).

Stop it with `ctrl-C`. Snap the browser window to the right side of your
screen via macOS window tiling — that's your live results pane.

## Keybinding

Add this to `~/.config/zed/keymap.json` (create the file if it doesn't
exist; if it does, append the entry to the top-level array):

```json
[
  {
    "context": "Editor && extension == sql",
    "bindings": {
      "cmd-enter": ["task::Spawn", { "task_name": "dbt: run selection" }]
    }
  }
]
```

Note: Zed context expressions take **bare identifiers** as values, not
quoted strings — `extension == sql` is correct, `extension == "sql"`
won't parse.

## What `cmd-enter` does

In a SQL buffer, `cmd-enter` runs the task defined in `.zed/tasks.json`,
which calls `zed/run_query.py`. The script:

1. Deletes `local/zed_query_result.json` so the Streamlit pane shows a
   loading spinner immediately.
2. Reads SQL from `$ZED_SELECTED_TEXT` (or the whole file if no
   selection).
3. Refuses anything that doesn't start with `SELECT` / `WITH` / `(` —
   defense in depth, even though `dbt show` is read-only by design.
4. Invokes `dbt show --inline '<sql>' --output json --limit 20` from the
   project root. dbt handles compile + adapter + auth via your
   `profiles.yml`.
5. Parses the JSON (`{"show": [...rows]}`) out of dbt's stdout, extracts
   columns from the first row's keys.
6. Atomically writes `local/zed_query_result.json` with the result (or
   an error payload).

The Streamlit pane (`pane.py`) polls the file once per second via
`@st.fragment(run_every=1.0)` and re-renders on every change.

## Configuration

- **dbt project root** — auto-detected by walking up the filesystem from
  `zed/run_query.py` looking for `dbt_project.yml`. Override via
  `$ZED_DBT_PROJECT_DIR` if needed.
- **Limit** — hardcoded to 20 in `run_query.py` (`LIMIT_DEFAULT = 20`).
  Edit there to change. dbt show ignores any `LIMIT` in your selection
  and applies its own.
- **Output port** — Streamlit defaults to 8501 in `dbt_pane.sh`.
  Edit `PORT=` to change.
- **Theme** — `dbt_pane.sh` passes One Dark colors via
  `--theme.*` flags. Edit there if you'd like a different palette.

## Where the task output goes

By default Zed tasks open in a tab inside the bottom terminal dock. For
a right-side split layout (recommended):

1. `cmd-J` to open the terminal dock.
2. `cmd-d` to split the dock into two side-by-side panes.
3. Click the right pane so it's focused.
4. Run `cmd-enter` once — the task tab lands in that right pane.

From then on, `use_new_terminal: false` in `tasks.json` makes every
cmd-enter reuse the same tab — no new tabs piling up.

Stderr is also tee'd to `local/zed_query_last.log` (configured in
`.zed/tasks.json`) so you can inspect the last run's errors even if
you've closed the terminal tab.

## Requirements

- dbt 1.5 or later (for `dbt show --inline --output json`).
- A working `profiles.yml` — verify with `dbt debug`.
- [`uv`](https://docs.astral.sh/uv/) (used by `run_query.py` and
  `dbt_pane.sh` to manage Python deps).
- macOS (the `dbt_pane.sh` script uses `open` for browser launch).
  On Linux, edit it to use `xdg-open`.
