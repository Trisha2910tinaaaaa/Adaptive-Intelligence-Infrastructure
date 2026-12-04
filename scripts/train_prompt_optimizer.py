"""Fine-tune Flan-T5 as a directive-preserving prompt optimizer (base paper, Sec. III / Algorithm 1 Phase 2).

Paper configuration: google/flan-t5-base, 10 epochs, batch size 16, learning rate 1e-4,
teacher forcing with cross-entropy loss.

The paper's PromptRewrite-1200 dataset was not provided with this project. Supply your own CSV with
columns `verbose` and `concise` (concise prompts should start with an action verb, as in the paper).

Usage (requires `pip install -r requirements-ml.txt`, a GPU is strongly recommended):
    python scripts/train_prompt_optimizer.py --data pairs.csv --out checkpoints/prompt-optimizer
Then set PROMPT_OPTIMIZER_MODEL=checkpoints/prompt-optimizer in .env and restart the app.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.engine.prompt_optimizer import MODEL_PREFIX  # noqa: E402  (keep inference/training prefix identical)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, help="CSV with 'verbose' and 'concise' columns")
    ap.add_argument("--out", required=True, help="Output directory for the checkpoint")
    ap.add_argument("--model", default="google/flan-t5-base")
    ap.add_argument("--epochs", type=int, default=10)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--val-split", type=float, default=0.1)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    import pandas as pd
    from datasets import Dataset
    from transformers import (AutoModelForSeq2SeqLM, AutoTokenizer, DataCollatorForSeq2Seq, Seq2SeqTrainer,
                              Seq2SeqTrainingArguments)

    df = pd.read_csv(args.data).dropna(subset=["verbose", "concise"])
    if len(df) < 20:
        sys.exit("Need at least 20 verbose/concise pairs.")
    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForSeq2SeqLM.from_pretrained(args.model)

    def encode(batch):
        enc = tok([MODEL_PREFIX + v for v in batch["verbose"]], max_length=512, truncation=True)
        enc["labels"] = tok(text_target=batch["concise"], max_length=128, truncation=True)["input_ids"]
        return enc

    ds = Dataset.from_pandas(df[["verbose", "concise"]], preserve_index=False).train_test_split(test_size=args.val_split, seed=args.seed)
    ds = ds.map(encode, batched=True, remove_columns=["verbose", "concise"])

    targs = Seq2SeqTrainingArguments(
        output_dir=args.out, num_train_epochs=args.epochs, per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size, learning_rate=args.lr, eval_strategy="epoch",
        save_strategy="epoch", save_total_limit=2, load_best_model_at_end=True, metric_for_best_model="eval_loss",
        logging_steps=20, seed=args.seed, report_to=[], predict_with_generate=False)
    trainer = Seq2SeqTrainer(model=model, args=targs, train_dataset=ds["train"], eval_dataset=ds["test"],
                             data_collator=DataCollatorForSeq2Seq(tok, model=model), processing_class=tok)
    trainer.train()   # teacher forcing + cross-entropy are the seq2seq defaults
    trainer.save_model(args.out)
    tok.save_pretrained(args.out)
    print(f"Saved checkpoint to {args.out}. Set PROMPT_OPTIMIZER_MODEL={args.out}")


if __name__ == "__main__":
    main()
