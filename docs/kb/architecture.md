# lab-snapshot — Architecture

## What is this

lab-snapshot is a vCenter snapshot CLI with create, list and prune subcommands. `create` and `prune` follow a STAGE->PAUSE->SUBMIT pattern with dry-run as the default.

## Module breakdown

| Name | Purpose |
|---|---|
| `cli.py` | create/list/prune subcommands, dry-run default, confirmation gate, plain errors |
| `__main__.py` | `python -m lab_snapshot` |
| `config.py` | Pydantic BaseSettings with RO/RW credentials |
| `session.py` | SmartConnect context manager with SSL verification (CA bundle or thumbprint) |
| `idempotent_creator.py` | Builds the create plan; skips if the exact name exists |
| `prune_planner.py` | Leaf-first removal plan by age or count; re-matches it to the RW session |
| `tree_walker.py` | DFS walk of the snapshot tree |
| `executor.py` | Runs the snapshot tasks |
| `reporter.py` | Output formatting and atomic run-log writing |
| `models.py` | Dataclasses for SnapshotInfo, CreatePlan, PrunePlan |

## Key design decisions

- **STAGE->PAUSE->SUBMIT** — nothing changes without `--no-dry-run`; a live run also prompts unless `--yes` is given.
- **RO/RW credential split** — previews and `list` use `LABSNAP_RO_*`; only a confirmed live run opens a session with `LABSNAP_RW_*`. See [rbac.md](../rbac.md).
- **Re-run safety** — create names are timestamped, so a later rerun makes a new snapshot; only an identical name (same second) is skipped. Do not schedule `create` expecting it to skip.
- **Preview check** — prune refuses if a planned snapshot is gone or a subtree to be removed gained a snapshot.

## Integration points

- **vCenter API** via `pyVmomi` SmartConnect over HTTPS.
- **Run-logs** in a configurable directory (default `./logs`); fields in [cli.md](cli.md).

## Platform constraints

- Python 3.13.
- SSL verification is mandatory: CA bundle or SHA-1 thumbprint.
