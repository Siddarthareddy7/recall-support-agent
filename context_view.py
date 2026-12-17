"""Streamlit controls for local profile, recent sentiment and opt-in archives."""
from html import escape

import streamlit as st

from workspace_ui import display_time


def profile(context, customer):
    setup = context.setup(customer)
    with st.expander("Device & network", icon=":material/devices:"):
        st.caption("Saved locally for this demo profile. Leave fields blank to clear them.")
        with st.form(f"setup_{customer}"):
            labels = {"device": ("Device", "Galaxy S23"), "os": ("Operating system", "Android 14"),
                      "network": ("Network", "Home Wi-Fi"), "version": ("App version", "3.2.1")}
            values = {k: st.text_input(label, value=setup[k], placeholder=example,
                                       key=f"{customer}_{k}", max_chars=60)
                      for k, (label, example) in labels.items()}
            if st.form_submit_button("Save setup"):
                context.save_setup(customer, **values)
                setup = context.setup(customer)
                st.success("Saved for future suggestions.")
    return setup


def tone_history(context, customer):
    labels = context.tones(customer)
    if labels:
        st.caption(f"Recent messages · {labels.count('Negative')} of {len(labels)} negative")
        pills = "".join(f'<span class="tone {escape(s.lower())}">{escape(s)}</span>'
                        for s in reversed(labels))
        st.html(f'<div class="tone-line">{pills}</div>')
        st.caption("Oldest to newest across chats. Labels are model estimates.")


def archive(context, customer, name, reset, current_chat):
    st.subheader("Conversation history")
    st.caption(f"{name} · Local transcripts only. Switch profiles in Support chat.")
    threads = context.threads(customer)
    if not threads:
        st.info("Enable Save transcripts in Support chat before sending a message to keep a local copy.")
        return
    times = {t["chat"]: display_time(t["updated"]) for t in threads}
    chat = st.selectbox("Saved conversation", list(times),
                        format_func=lambda key: f"{times[key]} · {key[:6]}",
                        key=f"saved_{customer}")
    entries = context.transcript(customer, chat)
    if not entries:
        return
    topic = next((e["topic"] for e in reversed(entries) if e["topic"]), None)
    if topic and topic != "General" and st.button(f"Continue {topic} in a new chat",
                                                 key="continue_topic"):
        reset()
        st.session_state.resumed_chat = chat
        st.session_state.current = topic
        st.session_state.pending = f"I need more help with {topic}"
        st.rerun()
    if st.session_state.pop("resumed_chat", None):
        st.success("Your follow-up is ready in Support chat.")
    for entry in entries:
        with st.container(border=True):
            st.caption(f"{display_time(entry['created'])} · {entry['topic'] or 'General'}")
            for role, text in entry["lines"]:
                st.markdown(f"**{role}**")
                st.text(text)
    with st.expander("Manage this transcript"):
        st.caption("Removal affects this local transcript only. Ratings, tickets, analytics and cloud memories stay.")
        confirm = st.checkbox("Remove this transcript permanently", key=f"confirm_{customer}_{chat}")
        if st.button("Remove transcript", disabled=not confirm, key=f"forget_{customer}_{chat}"):
            context.forget(customer, chat)
            if chat == current_chat:
                reset()
            st.rerun()
