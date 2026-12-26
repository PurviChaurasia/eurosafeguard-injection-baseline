# EuroSafeGuard: indirect prompt injection

Extending [EuroSafeGuard](https://github.com/EuroSafeAI/EuroSafeGuard) to detect
indirect prompt injection in emails, web pages, tool outputs and code, without
over-blocking benign text.

**Phase:** collecting and understanding datasets and papers. No training yet.

## Setup

Needs [uv](https://docs.astral.sh/uv/).

```
uv sync
cp .env.example .env    # only if you need keys
uv run python src/check_setup.py
```

See `AGENTS.md` for the folder layout and working rules.
