"""Intent classification.

1. BertClassifier  : fine-tuned BERT (run `python train_bert.py`), used automatically when present.
2. LiteClassifier  : dependency-free Naive Bayes trained on data/complaints_seed.csv at startup.
                     Works offline, so the app is usable before BERT is trained.
"""
import csv
import math
import re
from collections import Counter, defaultdict

from .departments import LABELS

STOP = set("the a an is are was were of in on at to for and or our we my i it this that there has have had be been "
           "with from by as since near very not no so but please sir madam".split()) - {"no", "not"}


def tokens(text):
    words = [w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP]
    return words + [a + "_" + b for a, b in zip(words, words[1:])]


class LiteClassifier:
    name = "Lite Naive Bayes (offline fallback)"

    def __init__(self, rows):
        self.counts = defaultdict(Counter)
        self.docs = Counter()
        self.vocab = set()
        for text, label in rows:
            self.docs[label] += 1
            for t in tokens(text):
                self.counts[label][t] += 1
                self.vocab.add(t)
        self.labels = sorted(self.docs, key=LABELS.index) if set(self.docs) <= set(LABELS) else sorted(self.docs)
        self.total = {l: sum(c.values()) for l, c in self.counts.items()}

    @classmethod
    def from_csv(cls, path):
        with open(path, newline="", encoding="utf-8") as f:
            return cls([(r["text"], r["label"]) for r in csv.DictReader(f)])

    def predict(self, text):
        toks = tokens(text)
        V, alpha = len(self.vocab) + 1, 0.4
        logp = {}
        for l in self.labels:
            lp = math.log(self.docs[l] / sum(self.docs.values()))
            for t in toks:
                lp += math.log((self.counts[l][t] + alpha) / (self.total[l] + alpha * V))
            logp[l] = lp
        T = 4.0                                      # temperature keeps the bars readable
        m = max(logp.values())
        ex = {l: math.exp((v - m) / T) for l, v in logp.items()}
        z = sum(ex.values())
        return sorted(((l, ex[l] / z) for l in ex), key=lambda x: -x[1])


class BertClassifier:
    def __init__(self, model_dir):
        from transformers import pipeline  # lazy import
        self.pipe = pipeline("text-classification", model=str(model_dir), tokenizer=str(model_dir), top_k=None)
        self.name = "BERT (fine-tuned)"

    def predict(self, text):
        out = self.pipe(text, truncation=True, max_length=128)
        out = out[0] if out and isinstance(out[0], list) else out
        return sorted(((o["label"], float(o["score"])) for o in out), key=lambda x: -x[1])


def load_classifier(cfg):
    if cfg.bert_dir.exists() and any(cfg.bert_dir.iterdir()):
        try:
            return BertClassifier(cfg.bert_dir)
        except Exception as e:  # missing torch/transformers, corrupt model...
            print(f"[janvaani] BERT model not usable ({e}); using offline fallback")
    return LiteClassifier.from_csv(cfg.seed_csv)
