# lab-snapshot

Create, list and prune VM snapshots on vCenter/ESXi from the command line, for one or more VMs
at a time.

- `create` and `prune` only preview by default. Changes need `--no-dry-run`, and then ask for
  confirmation; `--yes` skips only that question.
- Previews and `list` use a read-only account. The read-write account is used only for a
  confirmed live run.
- TLS is always verified, with a CA bundle or a pinned certificate thumbprint.
- A live run writes a JSON run-log.

**It has never been run against a live vCenter or ESXi host while preparing this release.** The
tests use a fake vCenter. Try it on a disposable VM first. See [Known limits](#known-limits).

## Requirements

- Python 3.13 (3.14 is not allowed by `pyproject.toml`) and [uv](https://docs.astral.sh/uv/).
- A vCenter or ESXi host reachable over HTTPS.
- A read-only account and a snapshot account: [docs/rbac.md](docs/rbac.md).
- A CA bundle or certificate thumbprint: [docs/ssl-setup.md](docs/ssl-setup.md).

## Install

From a copy of this repository:

```bash
uv sync --all-groups
uv run lab-snapshot --help
```

Or install it as a command of its own with `uv tool install .`.

## Configure

```bash
cp .env.example .env
```

Edit `.env`: the host, both accounts, and exactly one of `LABSNAP_SSL_CA_BUNDLE` or
`LABSNAP_SSL_THUMBPRINT` (delete or comment out the other). The tool reads environment variables
and the `.env` file in the current directory. All settings:
[docs/kb/config.md](docs/kb/config.md).

## Usage

```bash
uv run lab-snapshot list web01 db01
uv run lab-snapshot create web01 db01 pre-upgrade                  # preview
uv run lab-snapshot create web01 db01 pre-upgrade --no-dry-run     # prompts, then creates
uv run lab-snapshot prune web01 --keep 3                           # preview
uv run lab-snapshot prune web01 --days 30 --no-dry-run             # prompts, then removes
```

### Example

Output from a run against the test suite's fake vCenter:

```text
$ uv run lab-snapshot list web01 db01
Snapshots for VM: web01
[poweredOff] base-install  (2026-09-27T07:48:50Z)
  [poweredOff] pre-patch  (2026-11-11T07:48:50Z)
    [poweredOff] pre-upgrade  (2026-12-24T07:48:50Z)
Snapshots for VM: db01
  (no snapshots)

$ uv run lab-snapshot prune web01 --keep 1
Prune plan for VM 'web01' (keep=1):
  Name                                      Created (UTC)              Reason
  ----------------------------------------  -------------------------  ------------------------
  pre-patch                                 2026-11-11T07:48:50Z       not among the 1 newest
  base-install                              2026-09-27T07:48:50Z       not among the 1 newest
Total: 2 snapshot(s) will be removed.
DRY RUN -- 2 snapshot(s) would be removed. Pass --no-dry-run to apply.
```

## Tests

No vCenter is needed.

```bash
uv sync --all-groups
uv run pytest -q
uv run ruff check .
uv run pyright
```

## Known limits

- Never run against a live vCenter or ESXi host while preparing this release. The `govc`
  commands in [docs/rbac.md](docs/rbac.md) were not run either, and the role may need more
  privileges.
- VM names must match exactly and be unique in the inventory.
- `create` is idempotent only within one second: the snapshot name ends in a timestamp, so
  running the same command later makes another snapshot.
- `prune --keep 0` and `prune --days 0` remove every snapshot of the named VMs.
- Tasks run one at a time; the first failure stops the run and earlier changes stay.
- In thumbprint mode the host name is not checked; only that exact certificate is accepted.
- There is no revert, rename or scheduling command.

## Documentation

| Doc | Purpose |
|---|---|
| [docs/kb/overview.md](docs/kb/overview.md) | What it does and its constraints |
| [docs/kb/cli.md](docs/kb/cli.md) | Commands, flags, run-logs |
| [docs/kb/errors.md](docs/kb/errors.md) | Exit codes and error messages |
| [docs/kb/config.md](docs/kb/config.md) | Environment variables and SSL |
| [docs/kb/architecture.md](docs/kb/architecture.md) | Modules and safety design |
| [docs/kb/dev-loop.md](docs/kb/dev-loop.md) | Build, test, lint |
| [docs/rbac.md](docs/rbac.md) | Least-privilege vSphere role and account bindings |

## License

MIT, see [LICENSE](LICENSE).
