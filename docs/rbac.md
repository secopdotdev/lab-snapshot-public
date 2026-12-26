# Least-privilege vSphere roles

| Account | Role | Used for |
|---|---|---|
| `labsnap-ro@vsphere.local` | built-in Read-Only (`ReadOnly` in govc) | previews and `list` |
| `labsnap-rw@vsphere.local` | custom `labsnap-snapshot` | confirmed live runs |

`labsnap-snapshot` holds exactly:

- `VirtualMachine.State.CreateSnapshot`
- `VirtualMachine.State.RevertToSnapshot`
- `VirtualMachine.State.RemoveSnapshot`

Never give `labsnap-ro` this role.

`VirtualMachine.State.RenameSnapshot` is left out: the tool never renames snapshots. The tool has no revert command either; `RevertToSnapshot` is included so the account can be used for a manual revert.

## Setup

**These commands change access on vCenter. They have not been run against a live vCenter; review them, and check them against your `govc` version, before you do.**

Both accounts must already exist. Run as a vCenter administrator:

```bash
export GOVC_URL=vcenter.example.com
export GOVC_USERNAME=administrator@vsphere.local
export GOVC_TLS_CA_CERTS=$HOME/.certs/vcenter-ca.pem   # see ssl-setup.md
read -rs GOVC_PASSWORD && export GOVC_PASSWORD

govc role.create labsnap-snapshot \
  VirtualMachine.State.CreateSnapshot \
  VirtualMachine.State.RevertToSnapshot \
  VirtualMachine.State.RemoveSnapshot

govc permissions.set -principal labsnap-ro@vsphere.local -role ReadOnly -propagate=true /
govc permissions.set -principal labsnap-rw@vsphere.local -role labsnap-snapshot -propagate=true /<datacenter>/vm/<lab-folder>
```

`permissions.set` replaces any role the account already has on that object. Bind the read-write role to the folder that holds your lab VMs, not to `/`: the role includes revert, so a leaked password could revert any VM it covers. Read-Only at `/` lets the tool find VMs by name.

## Check

```bash
govc role.ls labsnap-snapshot
govc permissions.ls /
govc permissions.ls /<datacenter>/vm/<lab-folder>
```

The role should show the three privileges, plus any `System.*` ones vCenter adds itself. Also check in the vSphere Client that neither account gets more access through a group, a global permission or a permission lower in the inventory.

## Not verified

- **Datastore space.** Broadcom's [required privileges for common tasks](https://techdocs.broadcom.com/us/en/vmware-cis/vsphere/vsphere/8-0/vsphere-security/vsphere-permissions-and-user-management-tasks/required-privileges-for-common-tasks.html) is the place to check whether taking a snapshot also needs `Datastore.AllocateSpace` on the datastore. If `create` fails with `NoPermission`, check this first. The role deliberately does not include it.
- That these roles are enough for `list`, `create` and `prune` on a real vCenter.
