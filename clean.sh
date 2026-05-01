#!/usr/bin/env bash
# Remove zed-dbt-pane files from a Zed workspace.
#
# Usage:
#   bash clean.sh [zed-workspace-dir]    # default: current directory
#
# Removes:
#   <workspace>/zed/run_query.py
#   <workspace>/zed/pane.py
#   <workspace>/zed/dbt_pane.sh
#   <workspace>/zed/README.md
#   <workspace>/zed/.gitignore
#   <workspace>/zed/local/                 (recursive)
#   <workspace>/zed/                       (if empty after the above)
#   The "dbt: run selection" entry in <workspace>/.zed/tasks.json. Other
#   tasks in that file are preserved. If our task was the only one, the
#   file is removed. If tasks.json has JSONC comments, prints a manual
#   removal hint and leaves the file alone.
#   <workspace>/.zed/                      (if empty after the above)
#
# Does NOT remove:
#   - The cmd-enter keybinding in ~/.config/zed/keymap.json (remove by hand).
#   - The kylejbrk/zed-dbt extension you may have dev-installed in Zed
#     (uninstall via Zed's extensions panel).

set -euo pipefail

target="${1:-.}"
target="$(cd "$target" && pwd)"

remove_file() {
    local path="$1"
    if [[ -f "$path" ]]; then
        rm "$path"
        echo "  - ${path#"$target/"}"
    fi
}

echo "Workspace : $target"
echo "Removed:"

remove_file "$target/zed/run_query.py"
remove_file "$target/zed/pane.py"
remove_file "$target/zed/dbt_pane.sh"
remove_file "$target/zed/README.md"
remove_file "$target/zed/.gitignore"

if [[ -d "$target/zed/local" ]]; then
    rm -rf "$target/zed/local"
    echo "  - zed/local/"
fi

if [[ -d "$target/zed" ]] && [[ -z "$(ls -A "$target/zed" 2>/dev/null)" ]]; then
    rmdir "$target/zed"
    echo "  - zed/ (empty)"
fi

# tasks.json — surgical removal that preserves other user tasks.
TASKS_DEST="$target/.zed/tasks.json" \
TASKS_REL=".zed/tasks.json" \
python3 - <<'PYEOF'
import json
import os
import sys

dest = os.environ["TASKS_DEST"]
rel = os.environ["TASKS_REL"]
LABEL = "dbt: run selection"

if not os.path.exists(dest):
    sys.exit(0)

with open(dest) as f:
    content = f.read()

try:
    tasks = json.loads(content)
except json.JSONDecodeError:
    print(f"  ! {rel} has JSONC comments — remove the '{LABEL}' entry manually.")
    sys.exit(0)

if not isinstance(tasks, list):
    sys.exit(0)

remaining = [t for t in tasks if not (isinstance(t, dict) and t.get("label") == LABEL)]

if len(remaining) == len(tasks):
    sys.exit(0)  # our task wasn't there

if not remaining:
    os.remove(dest)
    print(f"  - {rel}")
else:
    with open(dest, "w") as f:
        json.dump(remaining, f, indent=2)
        f.write("\n")
    print(f"  - {rel} (removed '{LABEL}'; kept {len(remaining)} other task(s))")
PYEOF

if [[ -d "$target/.zed" ]] && [[ -z "$(ls -A "$target/.zed" 2>/dev/null)" ]]; then
    rmdir "$target/.zed"
    echo "  - .zed/ (empty)"
fi

echo
echo "zed-dbt-pane removed from $target"
echo
echo "Manual cleanup remaining (if you want a complete removal):"
echo "  - The cmd-enter keybinding in ~/.config/zed/keymap.json."
