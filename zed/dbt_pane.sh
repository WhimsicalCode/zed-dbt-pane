#!/usr/bin/env bash
# Launch the dbt query results Streamlit pane.
#
# Run once per session. Leave it running in a terminal; cmd-enter in Zed
# writes results to local/zed_query_result.json and the pane auto-refreshes.
# Stop with ctrl-C.

set -euo pipefail

cd "$(dirname "$0")/.."

PORT=8501

# Streamlit opens the default browser itself once the server is ready
exec uv run --with streamlit \
    streamlit run zed/pane.py \
    --server.port "$PORT" \
    --server.address 127.0.0.1 \
    --server.runOnSave true \
    --browser.gatherUsageStats false \
    --client.toolbarMode minimal \
    --client.showErrorDetails false \
    --theme.base dark \
    --theme.backgroundColor "#282c34" \
    --theme.secondaryBackgroundColor "#21252b" \
    --theme.textColor "#abb2bf" \
    --theme.primaryColor "#61afef"
