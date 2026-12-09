import inspect

from transformers import Trainer, TrainingArguments

sig = inspect.signature(TrainingArguments.__init__)
keys = [
    "fp16",
    "report_to",
    "optim",
    "warmup_ratio",
    "lr_scheduler_type",
    "gradient_checkpointing",
    "remove_unused_columns",
    "dataloader_pin_memory",
    "logging_steps",
    "save_strategy",
]
print("missing", [key for key in keys if key not in sig.parameters])
print("trainer", list(inspect.signature(Trainer.__init__).parameters))
