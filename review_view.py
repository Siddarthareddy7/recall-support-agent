"""Local demo queue. No external desk or notification service is connected."""
import streamlit as st

from escalation import FAILURE_LIMIT, NEGATIVE_THRESHOLD, ticket_number
from workspace_ui import display_time


def panel(history, customer, tickets, reset):
    with st.container(border=True, key="queue"):
        st.markdown("#### :material/confirmation_number: Review queue")
        active = [t for t in tickets if not t["resolved"]]
        closed = [t for t in tickets if t["resolved"]]
        st.html(f'<div class="queue-count"><b>{len(active)} open</b> · {len(closed)} resolved</div>')
        for ticket in active:
            number = ticket_number(ticket)
            with st.expander(f"{number} · {ticket['topic']}", expanded=True):
                st.markdown("**Awaiting human review**")
                st.write(ticket["reason"])
                st.caption(f"Opened {display_time(ticket['created'])}")
                if ticket["steps"]:
                    st.markdown("**Failed steps**")
                    for i, step in enumerate(ticket["steps"], 1):
                        st.caption(f"{i}. {step}")
                if st.button(f"Resolve {number}", key=f"resolve_{ticket['id']}",
                             help="Close this demo ticket and start a fresh chat.",
                             use_container_width=True):
                    history.resolve_ticket(customer, ticket["id"])
                    reset()
                    st.rerun()

        if closed:
            with st.expander("Resolved tickets"):
                for ticket in closed[:5]:
                    st.markdown(f"**{ticket_number(ticket)} · {ticket['topic']}**")
                    st.caption(f"Resolved {display_time(ticket['resolved'])}")
                    st.caption(ticket["reason"])
        with st.expander("Escalation rules"):
            st.caption(f"Ask for a human, mark {FAILURE_LIMIT} different fixes unsuccessful, "
                       f"or send a follow-up scoring at least {NEGATIVE_THRESHOLD:.0%} negative after a failed fix.")
            st.caption("Only this demo profile’s tickets appear here. No messages are sent to staff.")
