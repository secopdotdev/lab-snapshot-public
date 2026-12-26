# Configuration

`LabSnapConfig` (`src/lab_snapshot/config.py`) reads environment variables and a `.env` file in the current directory. An empty value counts as unset. Start from [`.env.example`](../../.env.example).

| Variable | Required | Default | Description |
|---|---|---|---|
| `LABSNAP_HOST` | yes | | vCenter FQDN or IP |
| `LABSNAP_PORT` | no | `443` | API port |
| `LABSNAP_RO_USER` | yes | | Read-only account, used for previews and `list` |
| `LABSNAP_RO_PASS` | yes | | Its password |
| `LABSNAP_RW_USER` | yes | | Snapshot account, used only for live runs |
| `LABSNAP_RW_PASS` | yes | | Its password |
| `LABSNAP_SSL_CA_BUNDLE` | one of the two | | Path to the vCenter CA bundle (PEM) |
| `LABSNAP_SSL_THUMBPRINT` | one of the two | | SHA-1 certificate thumbprint |
| `LABSNAP_LOG_DIR` | no | `./logs` | Run-log directory, created if absent |

Every command, including `list` and dry runs, needs all five required variables and one SSL variable.

Set exactly one SSL variable; both or neither is an error. See [ssl-setup.md](../ssl-setup.md).

Account roles: [rbac.md](../rbac.md).
