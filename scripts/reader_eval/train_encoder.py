"""Fine-tune a tiny encoder on make_pairs.py examples and export it as int8 ONNX (Stage 5.1, #38). Runs on Colab.

Needs PyTorch and transformers (Colab has both). The output folder holds what the laptop needs, and nothing else:
model.onnx (int8), tokenizer.json, labels.json and train-report.json.

    python scripts/reader_eval/train_encoder.py PAIRS.jsonl OUT_DIR [--base prajjwal1/bert-mini] [--epochs 3]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from factreader.encoder import LABELS, MAX_TOKENS  # noqa: E402


def load_tokenizer(base: str):
    """A fast tokenizer for `base`. Some small checkpoints (prajjwal1/bert-mini) ship only vocab.txt, which newer
    transformers can't turn into a tokenizer on their own, so build the standard uncased BERT WordPiece one from it."""
    from transformers import AutoTokenizer, PreTrainedTokenizerFast

    try:
        return AutoTokenizer.from_pretrained(base)
    except (ValueError, OSError):
        from huggingface_hub import hf_hub_download
        from tokenizers import BertWordPieceTokenizer

        wp = BertWordPieceTokenizer(hf_hub_download(base, "vocab.txt"), lowercase=True)
        return PreTrainedTokenizerFast(tokenizer_object=wp._tokenizer, unk_token="[UNK]", pad_token="[PAD]",
                                       cls_token="[CLS]", sep_token="[SEP]", mask_token="[MASK]",
                                       model_input_names=["input_ids", "token_type_ids", "attention_mask"])


def main():
    import numpy as np
    import torch
    from transformers import AutoModelForSequenceClassification, BertForSequenceClassification

    ap = argparse.ArgumentParser()
    ap.add_argument("pairs")
    ap.add_argument("out")
    ap.add_argument("--base", default="prajjwal1/bert-mini")       # MIT licence, 11M parameters
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--export-only", action="store_true", help="export OUT_DIR/hf (saved by an earlier run) again")
    args = ap.parse_args()
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"

    rows = [json.loads(line) for line in open(args.pairs, encoding="utf-8")]
    random.shuffle(rows)
    n_val = max(200, len(rows) // 20)
    val, train = rows[:n_val], rows[n_val:]
    counts = Counter(r["label"] for r in train)
    # Class weights: inverse square root of frequency, so "none" doesn't swamp the rare relations.
    cw = torch.tensor([(len(train) / max(1, counts[lab])) ** 0.5 for lab in LABELS], dtype=torch.float32)
    cw = (cw / cw.mean()).to(device)
    print(json.dumps({"train": len(train), "val": len(val), "labels": counts, "device": device}, default=dict))

    tok = load_tokenizer(args.base)
    if args.export_only:
        report = out / "train-report.json"
        prev = json.loads(report.read_text()) if report.exists() else {}
        model = BertForSequenceClassification.from_pretrained(out / "hf")
        export(model, tok, out, val, prev.get("epochs", []), counts, args.base)
        return
    kw = dict(num_labels=len(LABELS), id2label=dict(enumerate(LABELS)), label2id={lab: i for i, lab in enumerate(LABELS)})
    try:
        model = AutoModelForSequenceClassification.from_pretrained(args.base, **kw)
    except ValueError:
        # Old checkpoints such as prajjwal1/bert-mini have no model_type in config.json; they are plain BERT.
        model = BertForSequenceClassification.from_pretrained(args.base, **kw)
    model = model.to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    steps = args.epochs * ((len(train) + args.batch - 1) // args.batch)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=steps, pct_start=0.1)
    loss_fn = torch.nn.CrossEntropyLoss(weight=cw, reduction="none")

    def batches(data, size, shuffle):
        idx = list(range(len(data)))
        if shuffle:
            random.shuffle(idx)
        for i in range(0, len(idx), size):
            chunk = [data[j] for j in idx[i:i + size]]
            enc = tok([r["text"] for r in chunk], truncation=True, max_length=MAX_TOKENS, padding=True,
                      return_tensors="pt").to(device)
            y = torch.tensor([LABELS.index(r["label"]) for r in chunk], device=device)
            w = torch.tensor([float(r.get("weight", 1.0)) for r in chunk], device=device)
            yield enc, y, w

    def evaluate():
        model.eval()
        right = fact_tp = fact_fp = fact_fn = 0
        with torch.no_grad():
            for enc, y, _ in batches(val, 256, False):
                pred = model(**enc).logits.argmax(-1)
                right += (pred == y).sum().item()
                fact_tp += ((pred != 0) & (y != 0) & (pred == y)).sum().item()
                fact_fp += ((pred != 0) & (pred != y)).sum().item()
                fact_fn += ((y != 0) & (pred != y)).sum().item()
        model.train()
        p = fact_tp / max(1, fact_tp + fact_fp)
        r = fact_tp / max(1, fact_tp + fact_fn)
        return {"accuracy": round(right / len(val), 3), "fact_precision": round(p, 3), "fact_recall": round(r, 3),
                "fact_f1": round(2 * p * r / max(1e-9, p + r), 3)}

    t0 = time.time()
    model.train()
    history = []
    for epoch in range(args.epochs):
        total = 0.0
        for k, (enc, y, w) in enumerate(batches(train, args.batch, True)):
            loss = (loss_fn(model(**enc).logits, y) * w).sum() / w.sum()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad()
            total += loss.item()
        report = {"epoch": epoch + 1, "loss": round(total / (k + 1), 4), **evaluate(),
                  "minutes": round((time.time() - t0) / 60, 1)}
        history.append(report)
        print(json.dumps(report))

    # Keep the trained weights first, so a failed export never costs a training run (--export-only reuses them).
    model.save_pretrained(out / "hf")
    export(model, tok, out, val, history, counts, args.base)


def export(model, tok, out, val, history, counts, base):
    """fp32 ONNX, then dynamic int8 quantisation for the laptop, then a check that the int8 file still agrees."""
    import numpy as np
    import torch

    model.eval().to("cpu")
    dummy = tok(["@ a @ is # b #"], return_tensors="pt")
    dummy["token_type_ids"] = torch.zeros_like(dummy["input_ids"])   # one segment only: always zeros
    fp32 = out / "model-fp32.onnx"
    torch.onnx.export(model, (dummy["input_ids"], dummy["attention_mask"], dummy["token_type_ids"]), str(fp32),
                      input_names=["input_ids", "attention_mask", "token_type_ids"], output_names=["logits"],
                      dynamic_axes={n: {0: "batch", 1: "seq"} for n in ["input_ids", "attention_mask", "token_type_ids"]}
                      | {"logits": {0: "batch"}}, opset_version=17, dynamo=False)
    from onnxruntime.quantization import QuantType, quantize_dynamic
    quantize_dynamic(str(fp32), str(out / "model.onnx"), weight_type=QuantType.QInt8)
    fp32.unlink()
    tok.backend_tokenizer.save(str(out / "tokenizer.json"))
    (out / "labels.json").write_text(json.dumps(LABELS))

    # Check the int8 file agrees with the trained model on the validation set.
    import onnxruntime as ort
    sess = ort.InferenceSession(str(out / "model.onnx"), providers=["CPUExecutionProvider"])
    sample = val[:500]
    enc = tok([r["text"] for r in sample], truncation=True, max_length=MAX_TOKENS, padding=True, return_tensors="np")
    feeds = {"input_ids": enc["input_ids"].astype(np.int64), "attention_mask": enc["attention_mask"].astype(np.int64)}
    feeds["token_type_ids"] = np.zeros_like(feeds["input_ids"])
    logits = sess.run(None, feeds)[0]
    agree = float((logits.argmax(1) == np.array([LABELS.index(r["label"]) for r in sample])).mean())
    size_mb = (out / "model.onnx").stat().st_size / 1e6
    (out / "train-report.json").write_text(json.dumps({"base": base, "epochs": history, "labels": counts,
                                                      "int8_val_accuracy": round(agree, 3),
                                                      "model_mb": round(size_mb, 1)}, indent=1, default=dict))
    print(json.dumps({"int8_val_accuracy": round(agree, 3), "model_mb": round(size_mb, 1)}))


if __name__ == "__main__":
    main()
