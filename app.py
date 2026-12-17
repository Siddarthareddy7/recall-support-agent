"""Streamlit runs this file again after each interaction."""
from base64 import b64encode
import os
import re
from pathlib import Path
from uuid import uuid4

import streamlit as st
from dotenv import load_dotenv

import agent
import context_view
from customer_context import Context, setup_tip, redact
import support_dashboard
import sentiment
import sentiment_view
import review_view
import services
from memory import History
import workspace_ui

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")
st.set_page_config(page_title="Recall · Customer support", page_icon="💬", layout="wide")
styles = (ROOT / "style.css").read_text(encoding="utf8")
for asset in ("mark", "welcome"):
    svg = (ROOT / "assets" / f"{asset}.svg").read_bytes()
    styles = styles.replace(f"{asset.upper()}_SVG", b64encode(svg).decode("ascii"))
st.html(f"<style>{styles}</style>")

# Demo profiles are fixed so names typed into a prompt cannot select another account.
PEOPLE = {"Maya Rao": "maya", "Arjun Shah": "arjun", "Priya Kumar": "priya"}
store = History(os.getenv("RECALL_DB") or ROOT / "data" / "support.sqlite3")
state = st.session_state


def new_chat():
    state.chat_id = uuid4().hex
    state.pop("resumed_chat", None)
    state.turns = []
    state.pending = None
    state.auto_followup = False
    state.attempts = []
    state.current = None
    state.pop("sentiment_example", None)


if "turns" not in state:
    new_chat()
state.setdefault("chat_id", uuid4().hex)


def connect():
    state.setdefault("checks", {})
    state.empty_submit = True
    for provider, switch in [("Hindsight", "use_cloud"), ("Groq", "use_groq")]:
        key = state[f"input_{provider}"].strip()
        if not key:
            continue
        if provider == "Hindsight":
            state.pop("memory_checks", None)
        state.empty_submit = False
        try:
            result = services.verify_key(provider, key, PEOPLE[state.profile])
        except services.ServiceError as error:
            state.checks[provider] = str(error)
            state[switch] = False
            state.pop(f"key_{provider}", None)
            state.pop(f"result_{provider}", None)
        else:
            state[f"key_{provider}"] = key
            state[f"result_{provider}"] = result
            state[switch] = True
            state.checks[provider] = None
    if not state.empty_submit:
        new_chat()


def disconnect():
    state.pop("memory_checks", None)
    for provider in ("Hindsight", "Groq"):
        state.pop(f"key_{provider}", None)
        state.pop(f"input_{provider}", None)
        state.pop(f"result_{provider}", None)
    state.pop("empty_submit", None)
    state.pop("checks", None)
    state.use_cloud = state.use_groq = False
    new_chat()


def live_memory_check(customer, key):
    """Check only the cloud adapter. A local match cannot count as a pass."""
    checks = state.setdefault("memory_checks", {})
    check = checks.get(customer)
    action = "Open a private browser window to sign in."
    st.caption("Writes one fictional sign-in fix to this Hindsight bank. "
               "It stays in the bank and may use credits. No SQLite or Groq calls.")
    start = st.button("Verify live memory", key="verify_live_memory")
    if start:
        # The unique tag is outside the support guides, so the agent ignores it.
        tag = f"verification-{uuid4().hex[:16]}"
        check = checks[customer] = {"tag": tag, "saved": False}
        with st.spinner("Saving test fix to Hindsight…"):
            try:
                services.Hindsight(customer, key=key).retain(tag, action, True)
                check["saved"] = True
            except services.ServiceError as error:
                check["error"] = str(error)
    if not check:
        return

    tag = check["tag"]
    retry = st.button("Retry retrieval only", key="retry_live_memory")
    if retry or (start and check["saved"]):
        check["matched"] = False
        check.pop("read_error", None)
        with st.spinner("Retrieving the test fix from Hindsight…"):
            try:
                rows = services.Hindsight(customer, key=key).recall(
                    f"What resolved the sign-in issue in {tag}?", tag)
                check["matched"] = any(row["topic"] == tag and row["action"] == action
                                       and row["worked"] == 1 for row in rows)
            except services.ServiceError as error:
                check["read_error"] = str(error)
    st.caption(f"recall-demo-{customer} · {tag}")
    if check.get("matched"):
        st.success(f"Hindsight saved and retrieved the same fix. {action}")
    else:
        if check["saved"]:
            st.info("Hindsight accepted the write.")
        else:
            st.error(f"Write unconfirmed. {check['error']}")
        if check.get("read_error"):
            st.error(f"Retrieval failed. {check['read_error']}")
        elif check["saved"]:
            st.warning("No exact match yet. Allow time for indexing, then retry retrieval.")


hindsight_key = state.get("key_Hindsight")
groq_key = state.get("key_Groq")
has_cloud = bool(hindsight_key or os.getenv("HINDSIGHT_API_URL") or os.getenv("HINDSIGHT_API_KEY"))
has_groq = bool(groq_key or os.getenv("GROQ_API_KEY"))
cloud = state.get("use_cloud", False) and has_cloud
groq = state.get("use_groq", False) and has_groq
enabled = state.get("memory", True)
mode = " + ".join(name for name, active in [
    ("Hindsight", cloud and enabled), ("Groq", groq)
] if active) or "Local mode"

with st.container(key="topbar"):
    brand, settings = st.columns([5, 1], vertical_alignment="center")
    brand.html(f"""
        <div class="mast">
          <div class="brand">Recall <span>Support workspace</span></div>
          <div class="mode"><i></i>{mode}</div>
        </div>""")

chat_tab, analytics_tab, history_tab = st.tabs([
    ":material/forum: Support chat", ":material/bar_chart: Analytics", ":material/history: History"
])
context = Context(store.path) if enabled else None
setup, archive_on = {}, False
desk, rail = chat_tab.columns([1.93, 1], gap="medium")
with rail:
    with st.container(border=True, key="customer"):
        st.markdown("#### Customer profile")
        initials, selector = st.columns([1, 5], vertical_alignment="center")
        name = selector.selectbox("Demo customer", list(PEOPLE), on_change=new_chat,
                                  label_visibility="collapsed", key="profile")
        customer = PEOPLE[name]
        initials.html(f'<div class="avatar">{"".join(word[0] for word in name.split())}</div>')
        st.toggle("Use memory", value=True, key="memory", on_change=new_chat,
                  help="Starts a new chat. Saves rated fixes, tickets, topics and sentiment locally. "
                       "When off, this chat won’t read or save history.")
        if enabled:
            archive_on = st.toggle("Save transcripts", key=f"archive_{customer}", on_change=new_chat,
                                   help="Starts a new chat. Saves message text and replies locally. "
                                        "Anyone using this demo can access them. Use fictional data only.")
            if archive_on:
                st.caption("Local recording on · Use fictional messages only.")
            setup = context_view.profile(context, customer)
        else:
            st.caption("History, tickets and analytics are paused.")
    rows = store.recent(customer) if enabled else []

with settings:
    with st.popover("Connections", icon=":material/tune:", use_container_width=True):
        st.markdown("#### Connections")
        st.caption(f"Hindsight bank · recall-demo-{customer}")
        st.caption("Enter one or both keys. Each check contacts only the corresponding provider. Refreshing the page clears session keys.")
        with st.form("api_keys", clear_on_submit=True):
            st.markdown("[Hindsight Cloud](https://ui.hindsight.ai/) · [Groq keys](https://console.groq.com/keys)")
            for provider in ("Hindsight", "Groq"):
                st.text_input(f"{provider} API key", type="password", key=f"input_{provider}",
                              autocomplete="off", placeholder="Paste key here")
            st.form_submit_button("Check & connect", type="primary", on_click=connect, use_container_width=True)
        if state.get("empty_submit"):
            st.caption("Enter at least one key to check.")
        for provider, error in state.get("checks", {}).items():
            if error:
                st.error(f"{provider} · {error}")
            else:
                st.success(f"{provider} · {state.get(f'result_{provider}', 'Key verified')}")
        st.toggle("Hindsight", key="use_cloud", disabled=not has_cloud, on_change=new_chat)
        st.caption("Shares queries and rated steps with Hindsight when memory is on.")
        if enabled and cloud:
            live_memory_check(customer, hindsight_key)
        st.toggle("Groq explanations", key="use_groq", disabled=not has_groq, on_change=new_chat)
        st.caption("Shares the selected step and supporting evidence with Groq.")
        if hindsight_key or groq_key:
            st.button("Clear session keys", on_click=disconnect)
        st.caption("Changing connections starts a new chat.")

def submit(message):
    state.pending = message
    state.auto_followup = False
    st.rerun()


def assistant_lines(turn):
    reply = turn["reply"]
    return [("Recall", turn["answer"]), ("Review", reply.review_reason),
            ("Suggested fix", reply.action), ("Setup", turn["tip"]),
            ("Groq", reply.explanation), ("Memory source", reply.source),
            ("Evidence", reply.evidence), ("Note", reply.memory_note),
            *[("Warning", warning) for warning in reply.warnings]]


def rate(turn, worked, typed_message=None):
    reply = turn["reply"]
    if typed_message:
        turn["typed_feedback"] = typed_message
        turn["feedback_sentiment"] = sentiment.analyze(typed_message)
    status = "Memory is off."
    if enabled:
        if typed_message:
            store.record_message(customer, reply.topic, turn["feedback_sentiment"]["label"])
        with st.spinner("Saving feedback…"):
            status = agent.remember(store, customer, reply, worked, cloud=cloud,
                                    hindsight_key=hindsight_key)
    if worked:
        turn["feedback"] = f"Resolved. {status}"
        state.attempts = []
    else:
        turn["feedback"] = f"Marked unsuccessful. {status}"
        state.attempts.append(reply.action)
        state.pending = "Try another step for the same issue"
        state.auto_followup = True
    if archive_on:
        context.append(customer, state.chat_id, reply.topic, [
            ("Customer", typed_message), ("Feedback", turn["feedback"])])
    st.rerun()


with desk, st.container(border=True, key="conversation"):
    title, reset = st.columns([2, 1], vertical_alignment="center")
    title.markdown("#### Conversation")
    reset.button("New chat", key="reset_chat", icon=":material/add:", on_click=new_chat, use_container_width=True)
    first = name.split()[0]
    if not state.turns and not state.pending:
        st.html(f"""<div class="hello">
                <h1>Hi {first},<br>how can I help?</h1>
                <p>Type your question or choose a topic below.</p></div>""")
        samples = [
            ("My Wi-Fi keeps dropping", "wifi"),
            ("I can’t sign in", "lock"),
            ("My payment failed", "credit_card"),
            ("The app keeps crashing", "smartphone"),
        ]
        if rows:
            if st.button("I’m having the same problem again", icon=":material/history:",
                         use_container_width=True, key="repeat_issue"):
                submit("I’m having the same problem again")
        for start in (0, 2):
            for col, (prompt, icon) in zip(st.columns(2), samples[start:start + 2]):
                if col.button(prompt, key=f"topic_{icon}", icon=f":material/{icon}:", use_container_width=True):
                    submit(prompt)

    if state.pending:
        prompt = state.pending
        automatic = state.get("auto_followup", False)
        tone = None if automatic else sentiment.analyze(prompt)
        with st.spinner("Checking support history…" if enabled else "Finding a troubleshooting step…"):
            reply = agent.answer(prompt, customer, store, memory=enabled, cloud=cloud,
                                 groq=groq, current=state.current, tried=state.attempts,
                                 hindsight_key=hindsight_key, groq_key=groq_key,
                                 groq_model=state.get("result_Groq"),
                                 negative=tone["scores"].get("Negative") if tone else None)
        if enabled and tone:
            store.record_message(customer, reply.topic, tone["label"])
        if reply.topic and reply.topic != state.current:
            state.current = reply.topic
            state.attempts = []
        answer = reply.message
        if tone and tone["scores"].get("Negative", 0) >= 0.60:
            answer = "I’m sorry you’re running into this.\n\n" + answer
        elif (tone and tone["scores"].get("Positive", 0) >= 0.65
              and not reply.topic and not reply.warnings and not reply.memory_note):
            answer = "Thanks for the feedback. Is there anything else I can help with?"
        tip = setup_tip(reply.topic, setup) if setup and reply.action else ""
        turn = {"prompt": "" if automatic else prompt, "reply": reply,
                "sentiment": tone, "answer": answer, "tip": tip}
        state.turns.append(turn)
        if archive_on:
            context.append(customer, state.chat_id, reply.topic,
                           [("Customer", turn["prompt"]), *assistant_lines(turn)])
        state.pending = None
        state.auto_followup = False

    latest_tone = None
    for i, turn in enumerate(state.turns):
        reply = turn["reply"]
        if turn["prompt"]:
            # A previous Streamlit session may contain turns from before this feature.
            if "sentiment" not in turn:
                turn["sentiment"] = sentiment.analyze(turn["prompt"])
            latest_tone = turn["sentiment"]
            with st.chat_message("user", avatar=":material/person:"):
                st.text(turn["prompt"])
                sentiment_view.summary(latest_tone)
        with st.chat_message("assistant", avatar=":material/forum:"):
            st.write(turn.get("answer", reply.message))
            if reply.review_reason:
                st.info(reply.review_reason)
                if reply.ticket_id:
                    st.caption("See Review queue for details. No external support team has been contacted.")
            if reply.action:
                st.markdown(f"**{reply.action}**")
            if turn.get("tip"):
                st.text(turn["tip"])
            if reply.explanation:
                st.text(reply.explanation)
                st.caption("Groq explanation")
            if reply.memory_note:
                st.info(reply.memory_note)
            for warning in reply.warnings:
                st.warning(warning)
            if reply.evidence:
                with st.expander(f"Why this step?  ·  {reply.source}"):
                    st.text(reply.evidence)
            elif reply.action:
                st.caption(f"{reply.topic}  ·  {reply.source}  ·  Local guide")

        if "feedback" in turn:
            if "typed_feedback" in turn:
                latest_tone = turn["feedback_sentiment"]
                with st.chat_message("user", avatar=":material/person:"):
                    st.text(turn["typed_feedback"])
                    sentiment_view.summary(latest_tone)
            st.caption(turn["feedback"])
        elif i == len(state.turns) - 1 and reply.action:
            if enabled and context.needs_attention(customer, reply.topic):
                st.warning("Two or more recent messages about this open issue sounded negative. "
                           "Would you like someone to review the case?")
                if st.button("Request local review", key="priority_review"):
                    submit("Please escalate this issue to a human")
            yes, no = st.columns(2)
            worked = yes.button("That worked", icon=":material/check:", type="primary", use_container_width=True)
            failed = no.button("Try another fix", icon=":material/refresh:", use_container_width=True,
                               help="Marks this fix unsuccessful. Two failed steps open a local review ticket when memory is on.")
            if worked or failed:
                rate(turn, worked)

    if message := st.chat_input("Describe your issue…", max_chars=500):
        message = redact(message.strip())
        if message and state.turns:
            last = state.turns[-1]
            phrase = message.lower().replace("’", "'").rstrip(".!")
            if last["reply"].action and "feedback" not in last:
                if phrase in {"that worked", "it worked", "resolved", "fixed", "that fixed it"}:
                    rate(last, True, message)
                if re.fullmatch(r"((it|that) )?(didn't work|did not work|still not working|not working|try another fix)", phrase):
                    rate(last, False, message)
        if message:
            submit(message)
    st.caption(":material/lock:  Demo workspace · Keep passwords and payment details private.")

    if state.turns:
        with st.expander("How did the agent decide?", icon=":material/psychology:"):
            latest = state.turns[-1]
            scores = agent.similarities(latest["prompt"])
            st.caption("1 · Compare the message with four guides using TF-IDF and cosine similarity. Scores measure word overlap, not probability.")
            for topic, score in sorted(scores.items(), key=lambda pair: -pair[1]):
                st.progress(min(1.0, score), text=f"{topic}  ·  {score:.2f}")
            match = latest["reply"]
            if max(scores.values()) == 0:
                st.caption("No direct match. A follow-up can use the current chat or the most recent relevant feedback.")
            st.caption(f"2 · Selected topic — {match.topic or 'Needs clarification'}. Memory source — {match.source}.")
            if match.review_reason:
                st.caption(f"3 · Troubleshooting paused. {match.review_reason}")
            else:
                st.caption("3 · Prefer a successful step, skip failed ones, and ask for feedback. This updates the history without retraining the model.")

# Read tickets after rendering the chat so new escalations appear immediately.
with rail:
    tickets = store.tickets(customer) if enabled else []
    has_open = any(not ticket["resolved"] for ticket in tickets)
    if has_open:
        review_view.panel(store, customer, tickets, new_chat)
    if latest_tone:
        sentiment_view.panel(latest_tone, context, customer)
    if enabled:
        workspace_ui.memory_panel(rows)
        if not has_open:
            review_view.panel(store, customer, tickets, new_chat)
    if not latest_tone:
        sentiment_view.panel(None, context, customer)

with analytics_tab:
    if enabled:
        support_dashboard.render(store, PEOPLE)
    else:
        st.info("Analytics are paused. Turn on Use memory in Support chat to show saved data.")

with history_tab:
    if enabled:
        context_view.archive(context, customer, name, new_chat, state.chat_id)
    else:
        st.info("Turn on Use memory in Support chat to see saved conversations.")
