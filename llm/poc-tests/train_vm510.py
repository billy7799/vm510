"""Fine-tune Qwen2.5-1.5B-Instruct with PEFT LoRA on the VM510 CUDA GPU."""
import argparse
import json
import time
from pathlib import Path


BASE = "Qwen/Qwen2.5-1.5B-Instruct"


def supervised_tokens(tokenizer, messages, limit):
    prompt = tokenizer.apply_chat_template(messages[:-1], tokenize=True, add_generation_prompt=True)
    complete = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=False)
    if complete[:len(prompt)] != prompt:
        raise ValueError("Chat template did not produce a stable prompt boundary")
    if not len(prompt) < len(complete) <= limit:
        raise ValueError(f"Training item has {len(complete)} tokens; maximum is {limit}")
    return {"input_ids": complete, "labels": [-100] * len(prompt) + complete[len(prompt):]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default=BASE)
    parser.add_argument("--revision", default="main")
    parser.add_argument("--epochs", type=float, default=3.0)
    parser.add_argument("--max-length", type=int, default=1536)
    args = parser.parse_args()
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments, set_seed

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise SystemExit("A CUDA GPU with BF16 support is required on VM510")
    args.output.mkdir(parents=True, exist_ok=False)
    set_seed(42)
    started = time.monotonic()
    tokenizer = AutoTokenizer.from_pretrained(args.model, revision=args.revision)
    training = [
        supervised_tokens(tokenizer, json.loads(line)["messages"], args.max_length)
        for line in args.data.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    if not training:
        raise ValueError("Training dataset is empty")

    def collate(batch):
        size = max(len(item["input_ids"]) for item in batch)
        def padded(key, value):
            return [item[key] + [value] * (size - len(item[key])) for item in batch]
        return {
            "input_ids": torch.tensor(padded("input_ids", tokenizer.pad_token_id)),
            "labels": torch.tensor(padded("labels", -100)),
            "attention_mask": torch.tensor([
                [1] * len(item["input_ids"]) + [0] * (size - len(item["input_ids"])) for item in batch
            ]),
        }

    model = AutoModelForCausalLM.from_pretrained(args.model, revision=args.revision, torch_dtype=torch.bfloat16)
    revision = getattr(model.config, "_commit_hash", None) or args.revision
    model.config.use_cache = False
    model = get_peft_model(model, LoraConfig(
        task_type="CAUSAL_LM", r=16, lora_alpha=32, lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj"], bias="none",
    ))
    model.print_trainable_parameters()
    trainer = Trainer(
        model=model, train_dataset=training, data_collator=collate,
        args=TrainingArguments(
            output_dir=str(args.output/"trainer"), bf16=True, num_train_epochs=args.epochs,
            per_device_train_batch_size=2, gradient_accumulation_steps=4,
            learning_rate=1e-4, warmup_ratio=0.1, logging_steps=2, save_strategy="no",
            report_to="none", seed=42, data_seed=42, optim="adamw_torch",
        ),
    )
    fit = trainer.train()
    adapter = args.output/"adapter"
    model.save_pretrained(adapter)
    tokenizer.save_pretrained(adapter)
    del trainer, model
    torch.cuda.empty_cache()
    original = AutoModelForCausalLM.from_pretrained(args.model, revision=revision, torch_dtype=torch.bfloat16)
    fused = PeftModel.from_pretrained(original, adapter).merge_and_unload(safe_merge=True)
    fused.config.use_cache = True
    fused.save_pretrained(args.output/"merged", safe_serialization=True)
    tokenizer.save_pretrained(args.output/"merged")
    manifest = {
        "base": args.model, "revision": revision, "training_examples": len(training),
        "gpu": torch.cuda.get_device_name(0), "seed": 42, "r": 16, "alpha": 32,
        "epochs": args.epochs, "train_metrics": fit.metrics,
        "seconds_including_load_and_merge": time.monotonic() - started,
    }
    (args.output/"training.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()
