#!/usr/bin/env python3
"""Fine-tune BERT on data/complaints_seed.csv and save it to models/bert-complaints.

  pip install -r requirements-ml.txt
  python train_bert.py                                   # bert-base-uncased, 8 epochs
  python train_bert.py --base bert-base-multilingual-cased --epochs 10
  python train_bert.py --csv my_labelled_complaints.csv  # add your own data (columns: text,label)

Add more real, labelled complaints to the CSV for better accuracy. The app picks the model up automatically.
"""
import argparse
import csv
import random

from janvaani.config import Config
from janvaani.departments import LABELS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    ap.add_argument("--base", default="bert-base-uncased")
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=3e-5)
    a = ap.parse_args()

    import numpy as np
    import torch
    from transformers import (AutoModelForSequenceClassification, AutoTokenizer, Trainer, TrainingArguments)

    cfg = Config().ensure_dirs()
    rows = list(csv.DictReader(open(a.csv or cfg.seed_csv, encoding="utf-8")))
    labels = [l for l in LABELS if any(r["label"] == l for r in rows)]
    l2i = {l: i for i, l in enumerate(labels)}
    random.seed(7)
    random.shuffle(rows)
    cut = int(len(rows) * 0.85)
    train, val = rows[:cut], rows[cut:]

    tok = AutoTokenizer.from_pretrained(a.base)
    model = AutoModelForSequenceClassification.from_pretrained(
        a.base, num_labels=len(labels), id2label=dict(enumerate(labels)), label2id=l2i)

    class DS(torch.utils.data.Dataset):
        def __init__(self, rs):
            self.enc = tok([r["text"] for r in rs], truncation=True, padding=True, max_length=64)
            self.y = [l2i[r["label"]] for r in rs]

        def __len__(self):
            return len(self.y)

        def __getitem__(self, i):
            item = {k: torch.tensor(v[i]) for k, v in self.enc.items()}
            item["labels"] = torch.tensor(self.y[i])
            return item

    def metrics(p):
        return {"accuracy": float((np.argmax(p.predictions, axis=1) == p.label_ids).mean())}

    args = TrainingArguments(output_dir=str(cfg.models_dir / "_runs"), num_train_epochs=a.epochs,
                             per_device_train_batch_size=a.batch, per_device_eval_batch_size=a.batch,
                             learning_rate=a.lr, weight_decay=0.01, eval_strategy="epoch", save_strategy="no",
                             logging_steps=10, report_to=[])
    trainer = Trainer(model=model, args=args, train_dataset=DS(train), eval_dataset=DS(val), compute_metrics=metrics)
    trainer.train()
    print("Validation:", trainer.evaluate())
    cfg.bert_dir.mkdir(parents=True, exist_ok=True)
    trainer.save_model(str(cfg.bert_dir))
    tok.save_pretrained(str(cfg.bert_dir))
    print(f"Saved fine-tuned BERT to {cfg.bert_dir}. Restart the app to use it.")


if __name__ == "__main__":
    main()
