"""Streamlit views for the local classifier. No chat or cloud calls here."""
from html import escape

import streamlit as st

from sentiment import analyze
from context_view import tone_history


def summary(result):
    label = result["label"]
    scores = result["scores"]
    score = f"{scores[label]:.0%} model score" if label in scores else "Low evidence"
    st.html(f'<div class="tone-line"><span class="tone {label.lower()}">{label}</span>'
            f'<span>{score}</span></div>')


def breakdown(result):
    if not result["scores"]:
        st.caption("No familiar words. Try a longer English message.")
        return
    for label, score in result["scores"].items():
        st.html(f"""<div class="tone-bar">
            <span>{label}</span><strong>{score:.0%}</strong>
            <div><i class="{label.lower()}" style="width:{score:.2%}"></i></div>
        </div>""")
    if result["terms"]:
        terms = " · ".join(escape(word) for word in result["terms"])
        st.html(f'<div class="terms"><b>Supporting words</b><br>{terms}</div>')
    else:
        st.caption("The model has no clear winner.")
    st.caption("Scores compare the three labels. They don’t measure emotional intensity.")


def panel(result, context=None, customer=None):
    with st.container(border=True, key="sentiment"):
        st.markdown("#### :material/monitoring: Message sentiment")
        if result:
            summary(result)
            st.caption("Latest customer message · Local ML")
            with st.expander("See model scores"):
                breakdown(result)
        else:
            st.caption("Send a message to see its estimated tone.")
        if context:
            tone_history(context, customer)
        with st.expander("Try sentiment analysis"):
            st.caption("Experiment locally without saving a message or calling either API.")
            sample = st.text_input("Sample message", key="sentiment_example",
                                   placeholder="Thanks, that worked!", max_chars=500)
            if sample.strip():
                prediction = analyze(sample)
                summary(prediction)
                breakdown(prediction)
