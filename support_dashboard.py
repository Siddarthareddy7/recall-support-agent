"""Streamlit analytics dashboard for the local demo profiles."""
from collections import Counter
from datetime import datetime, timedelta
from html import escape

import altair as alt
import pandas as pd
import streamlit as st

from support_metrics import CLOSED, FIXED, IST, OPEN, WAITING, percent, summarize

TONES = {"Positive": "#0b8272", "Neutral": "#5684c1", "Negative": "#db794d", "Unclear": "#b5bec9"}
STAGES = {FIXED: "#08766a", CLOSED: "#71b8ae", OPEN: "#7096c8", WAITING: "#e5a554"}


def kpis(data):
    count = data["total"]
    done = data["resolved"]
    review = data["escalated"]
    statuses = data["statuses"]
    values = [
        ("Cases", count, f'{len(data["topics"])} topics · {data["ratings"]} ratings'),
        ("Resolution rate", percent(done, count), f"{done} of {count} resolved"),
        ("Escalation rate", percent(review, count), f"{review} of {count} escalated"),
        ("Awaiting review", statuses[WAITING], f"{statuses[CLOSED]} tickets closed"),
    ]
    cards = "".join(f'<div><span>{name}</span><b>{value}</b><small>{detail}</small></div>'
                    for name, value, detail in values)
    st.html(f'<div class="kpis">{cards}</div>')


def topic_panel(data):
    st.markdown("#### :material/category: Cases by topic")
    st.caption("Case count by current status")
    topics = data["topics"]
    if not topics:
        st.caption("Choose a support topic in chat to start a case.")
        return
    counts = Counter((row["topic"], row["status"]) for row in data["cases"])
    peak = max(topics.values())
    bars = []
    for topic, total in topics.most_common():
        parts = ""
        for stage, color in STAGES.items():
            size = counts[topic, stage]
            if size:
                parts += (f'<i style="width:{size/peak:.3%};background:{color}" '
                          f'title="{stage} · {size}"></i>')
        bars.append(f'<div class="topic-name">{escape(topic)}<b>{total}</b></div>'
                    f'<div class="topic-track">{parts}</div>')
    key = "".join(f'<span><i style="background:{color}"></i>{stage} · {data["statuses"][stage]}</span>'
                  for stage, color in STAGES.items() if data["statuses"][stage])
    st.html(f'<div class="topic-list">{"".join(bars)}<div class="status-key">{key}</div></div>')


def sentiment_panel(counts):
    st.markdown("#### :material/monitoring: Customer sentiment")
    st.caption("Predicted tone of customer messages")
    total = sum(counts.values())
    start, stops, items = 0, [], []
    for label, color in TONES.items():
        n = counts[label]
        end = start + n / total if total else 0
        stops.append(f"{color} {start:.4%} {end:.4%}")
        items.append(f'<div><i style="background:{color}"></i>{label}'
                     f'<b>{n}</b><span>{percent(n, total)}</span></div>')
        start = end
    ring = f'conic-gradient({", ".join(stops)})' if total else "#eaf0f4"
    st.html(f"""<div class="sentiment-mix">
        <div class="tone-ring" style="background:{ring}"><div><b>{total}</b>messages</div></div>
        <div class="tone-key">{"".join(items)}</div></div>""")
    if not total:
        st.caption("No labels yet. Send a message with memory on. Older ratings have no sentiment label.")


def volume_chart(cases, since, today):
    counts = Counter(case["opened"].date() for case in cases)
    if not counts:
        return
    start = since or min(counts)
    hourly = start == today
    if hourly:
        hours = Counter(c["opened"].hour for c in cases)
        times = [f"{hour:02d}:00" for hour in range(24)]
        values = [hours[hour] for hour in range(24)]
    else:
        days = pd.date_range(start, today)
        times = [day.strftime("%d %b %Y") for day in days]
        values = [counts[day.date()] for day in days]
    series = pd.DataFrame({"Time": times, "Cases": values})
    with st.container(border=True):
        st.markdown("#### Hourly case volume" if hourly else "#### Daily case volume")
        st.caption("Opened today by hour · IST" if hourly else "Cases opened each day · IST")
        chart = alt.Chart(series).mark_bar(
            color="#0b8272", cornerRadiusTopLeft=4, cornerRadiusTopRight=4
        ).encode(
            x=alt.X("Time:O", sort=times, title=None,
                    axis=alt.Axis(labelAngle=0, labelOverlap="greedy", grid=False)),
            y=alt.Y("Cases:Q", title=None, axis=alt.Axis(tickMinStep=1, tickCount=4)),
            tooltip=[alt.Tooltip("Time:O", title="Hour" if hourly else "Date"), "Cases:Q"],
        ).properties(height=135).configure_view(stroke=None).configure_axis(
            domain=False, tickSize=0, labelPadding=8, labelColor="#506576", gridColor="#e9eff2",
        )
        st.altair_chart(chart, theme=None, use_container_width=True)


def case_table(cases, names):
    return pd.DataFrame([{
        "Opened (IST)": c["opened"].strftime("%Y-%m-%d %H:%M"),
        "Customer": names.get(c["customer"], "Demo profile"),
        "Topic": c["topic"], "Status": c["status"], "Rated steps": c["ratings"],
        "Ticket": f'RC-{c["ticket"]:04d}' if c["ticket"] else "—",
    } for c in reversed(cases)])


def render(store, people):
    names = {code: name for name, code in people.items()}
    title, a, b, refresh = st.columns([2.5, 1.55, 1.25, 1], vertical_alignment="center")
    title.markdown("### Support overview")
    selected = a.selectbox("Customer", ["All customers", *people], key="report_profile",
                           label_visibility="collapsed")
    windows = {"All time": None, "Today": 1, "Last 7 days": 7, "Last 30 days": 30}
    window = b.selectbox("Period", list(windows), key="report_period", label_visibility="collapsed")
    refresh.button("Refresh", icon=":material/refresh:", key="refresh_report", use_container_width=True)
    today = datetime.now(IST).date()
    days = windows[window]
    since = today - timedelta(days=days - 1) if days else None
    data = summarize(store.events(), people.get(selected), since)
    st.caption("Filtered by case opening date and message date for sentiment. All times in IST.")
    kpis(data)
    volume, tone = st.columns([1.15, 1])
    with volume, st.container(border=True, key="topics_chart"):
        topic_panel(data)
    with tone, st.container(border=True, key="tone_chart"):
        sentiment_panel(data["sentiment"])
    cases = data["cases"]
    if cases:
        volume_chart(cases, since, today)
        records = case_table(cases, names)
        with st.container(border=True):
            st.markdown("#### Case details")
            st.dataframe(records, hide_index=True, use_container_width=True)
            st.download_button("Download filtered cases", data=records.to_csv(index=False).encode("utf-8-sig"),
                               file_name="recall-cases.csv", mime="text/csv", icon=":material/download:")
    with st.expander("How are these numbers calculated?"):
        st.write("A case starts with a recognized support topic or ticket. Further messages and ratings "
                 "for that customer and topic belong to the same case until a fix works or a ticket closes.")
        st.write("Resolution rate = resolved cases ÷ all cases. Escalation rate = cases with a ticket ÷ "
                 "all cases. A closed ticket counts in both. A dash means there is no denominator.")
        st.write("Earlier activity starts at the first stored rating or ticket. Only new messages have "
                 "sentiment labels. Typed ratings count as messages. Button ratings, practice text, "
                 "automatic follow-ups and chats with memory off are excluded from sentiment.")
