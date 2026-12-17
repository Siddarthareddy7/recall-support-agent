"""Customer history display. All saved text is escaped before rendering as HTML."""
from html import escape

import streamlit as st

from support_metrics import local_time


def display_time(stamp):
    return local_time(stamp).strftime("%d %b %Y · %H:%M IST")


def memory_entry(row):
    label, color = ("Worked", "good") if row["worked"] else ("Failed", "bad")
    stamp = display_time(row["created"])
    return f"""
        <div class="memory-entry">
          <div class="log"><b>{escape(row["topic"])}</b><span class="{color}">{label}</span></div>
          <div>{escape(row["action"])}</div>
          <time>{stamp}</time>
        </div>"""


def memory_panel(rows):
    with st.container(border=True, key="history"):
        st.markdown("#### :material/history: Customer memory")
        if not rows:
            st.caption("Rate a fix in the conversation to save it here.")
            return
        st.html("".join(memory_entry(row) for row in rows[:2]))
        if len(rows) > 2:
            with st.expander(f"Earlier feedback ({len(rows) - 2})"):
                st.html("".join(memory_entry(row) for row in rows[2:]))
