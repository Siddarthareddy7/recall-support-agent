"""Train and inspect a small, local English support sentiment classifier."""
import csv
from functools import lru_cache
from pathlib import Path
import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

EXAMPLES = Path(__file__).parent / "examples"


def read_examples(filename):
    with (EXAMPLES / filename).open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    return [r["message"] for r in rows], [r["label"] for r in rows]


def normalize(text):
    text = text.lower().replace("’", "'")
    text = re.sub(r"\bwi[\s‐‑–-]*fi\b", "wifi", text)
    text = text.replace("can't", "cannot").replace("won't", "will not")
    text = text.replace("n't", " not")
    # Let "not helpful" have a separate weight from "helpful".
    return re.sub(r"\bnot\s+(?:really\s+|very\s+)?(\w+)", r"not not_\1", text)


@lru_cache(maxsize=1)
def train():
    messages, labels = read_examples("support_train.csv")
    model = make_pipeline(
        TfidfVectorizer(
            preprocessor=normalize, ngram_range=(1, 2), sublinear_tf=True,
            stop_words=["am", "very", "my", "the", "to", "with", "for", "this", "it", "is"],
        ),
        LogisticRegression(C=5, max_iter=500, random_state=42),
    )
    return model.fit(messages, labels)


def analyze(message):
    """Scores and strongest positive contributions for a single message."""
    vectorizer, classifier = train()
    row = vectorizer.transform([message])
    if not row.nnz:
        return {"label": "Unclear", "scores": {}, "terms": []}

    probabilities = classifier.predict_proba(row)[0]
    scores = dict(zip(classifier.classes_.tolist(), probabilities.tolist()))
    winner = int(probabilities.argmax())
    top, second = sorted(scores.values(), reverse=True)[:2]
    if top < 0.45 or top - second < 0.10:
        return {"label": "Unclear", "scores": scores, "terms": []}

    # A term contributes its TF-IDF value times the learned coefficient.
    names = vectorizer.get_feature_names_out()
    weights = classifier.coef_[winner]
    contributions = sorted(
        ((value * weights[i], names[i]) for i, value in zip(row.indices, row.data)),
        reverse=True,
    )
    terms = [term.replace("not_", "not ") for weight, term in contributions
             if weight > 0 and not term.startswith("not not_")][:3]
    return {"label": str(classifier.classes_[winner]), "scores": scores, "terms": terms}


def evaluate(filename="support_test.csv"):
    from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

    messages, labels = read_examples(filename)
    predicted = [analyze(text)["label"] for text in messages]
    classes = ["Negative", "Neutral", "Positive"]
    print(f"Correct: {sum(a == b for a, b in zip(labels, predicted))}/{len(labels)}")
    print(f"Accuracy including unclear as misses: {accuracy_score(labels, predicted):.1%}")
    print(classification_report(labels, predicted, labels=classes, zero_division=0))
    print("Rows: actual. Columns: predicted. Order: Negative, Neutral, Positive, Unclear")
    print(confusion_matrix(labels, predicted, labels=classes + ["Unclear"]))
    for text, actual, guess in zip(messages, labels, predicted):
        if actual != guess:
            print(f"{actual} -> {guess}: {text}")


if __name__ == "__main__":
    evaluate()
