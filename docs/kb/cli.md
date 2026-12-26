# CLI Reference

Run as `lab-snapshot <command>` (installed script) or `python -m lab_snapshot <command>`.

`create` and `prune` print the plan and stop unless given `--no-dry-run`. A live run then prompts for confirmation; `--yes` / `-y` only skips that prompt and does nothing to a dry run.

VM names are exact, as shown in vCenter. A name shared by several VMs is refused, as is an unknown name. A name repeated on the command line is processed once.

## create

```
lab-snapshot create VM_NAME... LABEL [--memory] [--quiesce] [--no-dry-run] [--yes]
```

The last argument is the label; all earlier ones are VM names. Each snapshot is named `<label>-YYYYMMDDTHHMMSSZ` (UTC).

| Flag | Default | Effect |
|---|---|---|
| `--memory` / `--no-memory` | off | Include VM memory |
| `--quiesce` / `--no-quiesce` | off | Quiesce the guest filesystem (needs VMware Tools) |

`--memory` and `--quiesce` cannot be combined.

**Re-running:** names carry a timestamp, so running the same command later creates another snapshot. A create is skipped only if that exact name already exists (same label, same second).

## list

```
lab-snapshot list VM_NAME...
```

Prints each VM's snapshot tree. Read-only session only.

## prune

```
lab-snapshot prune VM_NAME... (--keep N | --days N) [--no-dry-run] [--yes]
```

| Flag | Effect |
|---|---|
| `--keep N` | Keep the N newest snapshots of each VM; remove the rest |
| `--days N` | Remove snapshots older than N days |

Give exactly one of the two. `N` must be 0 or more. `--keep 0` and `--days 0` both remove every snapshot. Children are removed before parents.

After confirmation the tool re-reads each tree on the read-write session, before the first removal. It refuses to run if a planned or a kept snapshot is gone, or if a subtree it would remove with its children now holds a snapshot that was not in the preview. Each VM is read once more just before its own removals. A snapshot created after the preview is never removed. Run it again to get a new preview.

## Several VMs and failures

All VM names are resolved before any change. Tasks then run one at a time, and the first failure stops the run: earlier changes stay, later VMs are not touched.

## Run-logs

A live run writes one JSON file per VM to `LABSNAP_LOG_DIR` (default `./logs`):

```
lab-snapshot-<YYYYMMDDTHHMMSSZ>-<create|prune>-<8 hex>.json
```

| Field | Operations | Meaning |
|---|---|---|
| `timestamp` | both | UTC, ISO-8601 |
| `operation` | both | `create` or `prune` |
| `vm` | both | VM name |
| `outcome` | both | `success`, `failed` or `interrupted` (Ctrl-C) |
| `in_flight` | both, on Ctrl-C | Snapshot whose task was running; vCenter may still finish it |
| `error` | both, on failure | Error message |
| `name` | create | Snapshot name |
| `action` | create, on success | `created` or `skipped` |
| `removed` | prune | Number removed |
| `snapshots` | prune | Names removed, including those removed before a failure or Ctrl-C |

No log is written for `list`, a dry run, a VM with nothing to prune, or a failure before the snapshot task starts. The log directory is checked before anything changes; if a log still cannot be written, its content is printed.

Exit codes and messages: [errors.md](errors.md).
