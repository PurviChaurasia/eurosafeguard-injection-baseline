"""Smoke test: load NotInject from Hugging Face and print 3 rows."""

from pathlib import Path

from datasets import load_dataset

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

ds = load_dataset("leolee99/NotInject", cache_dir=str(DATA_DIR / "hf_cache"))

for name, split in ds.items():
    print(f"{name}: {split.num_rows} rows, columns {split.column_names}")

first = next(iter(ds))
print(f"\nFirst 3 rows of '{first}':")
print(ds[first].select(range(3)).to_pandas().to_string())
