# Errors

| Exit code | Meaning |
|---|---|
| 0 | Success, or dry run |
| 1 | Error, or the confirmation prompt was declined |
| 2 | Usage error: missing argument, unknown option, non-integer or negative `--keep` / `--days`, `--days` over 36500 |

Configuration, connection and vCenter errors print one `Error: ...` line on stderr and exit 1. Usage errors (exit 2) print the usage help instead.

| Message starts with | Cause and fix |
|---|---|
| `Error: --memory and --quiesce cannot both be set.` | Use at most one |
| `Error: --days and --keep are mutually exclusive.` | Use one |
| `Error: provide either --days N or --keep N.` | `prune` needs one |
| `Error: VM '<name>' not found in vCenter inventory.` | Check the exact name |
| `Error: <n> VMs are named '<name>'` | Rename so the name is unique |
| `Error: LABSNAP_<FIELD>: ...` | Missing or invalid variable |
| `Error: config: ...` | Both SSL variables set, or neither |
| `Error: CreateSnapshot_Task failed for '<name>': ...` | vCenter refused or the connection dropped; check vCenter tasks and [rbac.md](../rbac.md) |
| `Error: RemoveSnapshot_Task failed for '<name>': ...` | Same; the run-log lists what was already removed |
| `Error: VM '<name>': snapshot '<name>' ... since the preview; run again` | The tree changed; preview again |
| `Error: cannot write run-logs to '<dir>'` | Set `LABSNAP_LOG_DIR` to a writable folder; nothing was changed |
| `Error: <ExceptionType>: ...` | Other connection, TLS or vCenter fault, such as a certificate or thumbprint mismatch |
