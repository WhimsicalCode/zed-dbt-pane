"""Streamlit pane for cmd-enter query results.

Polls zed/local/zed_query_result.json once per second and renders whatever
the helper script (zed/run_query.py) most recently wrote.

State convention:
- File missing      -> centered loading spinner (cmd-enter just fired, or
                       no query has run yet)
- File present, success -> interactive results table
- File present, error   -> red error banner with compiled SQL expander

Launch with `bash zed/dbt_pane.sh`.
"""

import json
from pathlib import Path

import streamlit as st

SCRIPT_DIR = Path(__file__).resolve().parent
RESULT_PATH = SCRIPT_DIR / "local" / "zed_query_result.json"

st.set_page_config(
    page_title="dbt query results",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# this helps us center stuff, ie. the loader indicator
st.markdown(
    """
    <style>
      header[data-testid="stHeader"] { display: none; }
      [data-testid="stToolbar"] { display: none; }
      #MainMenu { visibility: hidden; }
      footer { visibility: hidden; }
      .block-container { padding: 0.6rem 1rem 0.5rem 1rem; max-width: 100%; }
      [data-testid="stAppViewContainer"] > .main { padding: 0; }
      [data-testid="stDataFrame"], [data-testid="stDataFrame"] > div { height: 75vh !important; }
      .zed-loader-wrap {
        position: fixed; inset: 0;
        display: flex; align-items: center; justify-content: center;
        pointer-events: none;
      }
      .zed-loader {
        width: 48px; height: 48px;
        border: 4px solid #3e4451;
        border-top-color: #61afef;
        border-radius: 50%;
        animation: zed-spin 0.9s linear infinite;
      }
      @keyframes zed-spin { to { transform: rotate(360deg); } }
    </style>
    """,
    unsafe_allow_html=True,
)


def _read_result() -> dict | None:
    """Return the parsed JSON, or None if the file is missing / mid-write."""
    if not RESULT_PATH.exists():
        return None
    try:
        return json.loads(RESULT_PATH.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def _show_loading():
    st.markdown(
        '<div class="zed-loader-wrap"><div class="zed-loader"></div></div>',
        unsafe_allow_html=True,
    )


@st.fragment(run_every=1.0)
def render():
    data = _read_result()
    if data is None:
        _show_loading()
        return

    status = data.get("status", "success")
    timestamp = data.get("timestamp", "")
    selection = data.get("selection", "")
    compiled = data.get("compiled", "")

    if status == "error":
        st.error(data.get("error", "Unknown error"))
        if selection:
            with st.expander("Selected SQL", expanded=False):
                st.code(selection, language="sql")
        if compiled:
            with st.expander("Compiled SQL", expanded=False):
                st.code(compiled, language="sql")
        return

    rows = data.get("rows", [])
    row_count = data.get("row_count", len(rows))
    duration = data.get("duration_seconds")
    duration_part = (
        f"  ·  {duration:.2f}s" if isinstance(duration, (int, float)) else ""
    )
    st.caption(f"{row_count} rows{duration_part}  ·  ran {timestamp}")

    if rows:
        st.dataframe(rows, width="stretch", hide_index=True, height="stretch")
    else:
        st.info("(query returned no rows)")

    if selection:
        with st.expander("Selected SQL", expanded=False):
            st.code(selection, language="sql")
    if compiled:
        with st.expander("Compiled SQL", expanded=False):
            st.code(compiled, language="sql")


render()
