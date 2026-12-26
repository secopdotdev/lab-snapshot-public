# Dev Loop

Python 3.13.

```bash
uv sync --all-groups
```

## Gates

All three must exit 0 before a commit.

```bash
uv run pytest -q       # no live vCenter needed
uv run ruff check .
uv run pyright         # strict mode
```

Coverage: `uv run pytest -q --cov=lab_snapshot --cov-report=term-missing`.

## Run locally

Needs a configured `.env` (see [config.md](config.md)). Start with `list`, which is read-only.

```bash
cp .env.example .env
uv run python -m lab_snapshot list <vm_name>
uv run python -m lab_snapshot create <vm_name> <label>      # preview
uv run python -m lab_snapshot prune <vm_name> --days 30     # preview
```

Add `--no-dry-run` to apply.
