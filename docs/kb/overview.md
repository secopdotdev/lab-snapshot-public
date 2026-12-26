# Overview

## Purpose

`lab-snapshot` creates, lists and prunes VM snapshots on vCenter/ESXi, for one or more VMs per command. Created snapshots are named `<label>-<UTC-timestamp>`. Pruning is by age or by count.

It uses pyVmomi (SOAP).

## Safety

`create` and `prune` follow STAGE (read-only session, print the plan) → PAUSE (exit on the default `--dry-run`, otherwise prompt) → SUBMIT (read-write session, execute, write a run-log). See [architecture.md](architecture.md).

## Constraints

- Exactly one of `LABSNAP_SSL_CA_BUNDLE` or `LABSNAP_SSL_THUMBPRINT` must be set.
- Separate read-only and read-write accounts; see [rbac.md](../rbac.md).
- Tests need no live vCenter.
- There is no revert, rename or scheduling command.
