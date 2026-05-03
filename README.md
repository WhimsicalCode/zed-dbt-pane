# zed-dbt-pane

A `cmd-enter` query runner with an interactive results pane for dbt
projects in [Zed](https://zed.dev).

## How it works

[<img width="1764" height="955" alt="zed-dbt-pane@2x" src="https://github.com/user-attachments/assets/55bf5dc4-272e-4cd7-bb83-d484eb39c088" />](https://whimsical.com/whimsical/zed-dbt-pane-2dfChKVpiZJx7s5uRJgedJ)

- `cmd-enter` triggers a Zed task that runs `zed/run_query.py`.
- The script invokes `dbt show --inline 'SQL' --output json --limit 20`,
  parses the result, and writes a JSON blob.
- A long-running [Streamlit](https://github.com/streamlit/streamlit) app
  (`zed/pane.py`, launched via `zed/dbt_pane.sh`) polls that JSON file
  once per second and re-renders an `st.dataframe` view.
- The Streamlit page is what you keep open in your browser as a "results
  pane" next to Zed.

## Multi-warehouse

This works with **any** dbt-supported warehouse — Postgres, Redshift,
Snowflake, BigQuery, DuckDB, Databricks, etc. — because all execution
goes through `dbt show`, which uses your project's `profiles.yml` for
auth and the dbt adapter for SQL dialect translation. The runner script
itself only depends on Python's stdlib.

## Demo

<img width="6016" height="3382" alt="2026-05-03 14 47 01" src="https://github.com/user-attachments/assets/76bfec19-07b2-4588-8b0e-d9679b7e50ac" />

## Install

```bash
git clone https://github.com/WhimsicalCode/zed-dbt-pane ~/zed-dbt-pane
bash ~/zed-dbt-pane/install.sh /path/to/your/zed/workspace
```

Pass your **Zed workspace root** (the directory you open in Zed), not
necessarily the dbt project root. The script searches the workspace for
the shallowest `dbt_project.yml` — works whether the dbt project is the
workspace itself or a subdirectory of it (handy for monorepos).

The install script:

1. Locates the dbt project under the workspace via depth-first BFS
   (skipping `dbt_packages/`, `.venv/`, `.git/`, `node_modules/`,
   `target/`).
2. Drops `zed/run_query.py`, `zed/pane.py`, `zed/dbt_pane.sh`,
   `zed/README.md`, `zed/.gitignore`, and `zed/local/` into the
   workspace.
3. Merges a `dbt: run selection` task into `.zed/tasks.json` — appending
   it to whatever tasks you already have (never clobbering your custom
   tasks). If the dbt project is in a subdirectory, the task includes
   `ZED_DBT_PROJECT_DIR=$ZED_WORKTREE_ROOT/<subpath>` so the runner
   knows where to invoke dbt.
4. Prints next steps (keybinding, optional LSP extension, launch
   command).

Existing files are never overwritten by default — re-running install.sh
is a silent no-op if everything's already in sync. To pull upstream
updates after a `git pull`, use `--update`:

```bash
cd ~/zed-dbt-pane && git pull
bash ~/zed-dbt-pane/install.sh --update /path/to/your/zed/workspace
```

After install, see `zed/README.md` inside the target workspace for the
keybinding setup and per-session launch instructions.

## Uninstall

```bash
bash ~/zed-dbt-pane/clean.sh /path/to/your/zed/workspace
```

Removes everything `install.sh` added. The cmd-enter keybinding in
`~/.config/zed/keymap.json` and the `kylejbrk/zed-dbt` LSP extension
(if you installed it as a companion) live outside the workspace; remove
those by hand.

## Updates

```bash
cd ~/zed-dbt-pane
git pull
```

Then apply updates to your Zed project

```bash
cd ~/path/to/your/zed/project
bash ~/zed-dbt-pane/install.sh . --update
```

## Requirements

- dbt 1.5 or later (for `dbt show --inline --output json`).
- A working `profiles.yml` — verify with `dbt debug`. If you can run
  `dbt build` normally, you're good.
- [`uv`](https://docs.astral.sh/uv/) on `$PATH`. The scripts use
  `uv run --with streamlit` and `uv run --script` to manage Python deps
  without polluting your project's lockfile.
- Zed 0.150+ (for the `task::Spawn` keybinding action and
  `extension == sql` context syntax).
- macOS (Linux works too if you edit `dbt_pane.sh` to use `xdg-open`
  instead of `open`).

## Companion: hover and cmd-click on `{{ ref(...) }}`

This package handles the **run-and-display** half of dbt power-user
ergonomics. For LSP-based navigation (hover, cmd-click on refs), install
[`kylejbrk/zed-dbt`](https://github.com/kylejbrk/zed-dbt) separately. The
two packages are independent — neither depends on the other.

## License

MIT — see [LICENSE](LICENSE).
