"""A fake vCenter: only the session and WaitForTask are patched; the rest is real."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

from lab_snapshot.session import SessionRole

ENV = {
    "LABSNAP_HOST": "vc.example.invalid",
    "LABSNAP_RO_USER": "ro",
    "LABSNAP_RO_PASS": "ro-pw",
    "LABSNAP_RW_USER": "rw",
    "LABSNAP_RW_PASS": "rw-pw",
    "LABSNAP_SSL_THUMBPRINT": "AA" * 20,
}


Spec = tuple[str, int, list[Any]]  # (name, age in days, child specs)


class FakeVCenter:
    """Each session gets its own objects, as a real server's references do."""

    def __init__(self, vms: dict[str, list[Spec]]) -> None:
        self.vms = vms
        self.removed: list[tuple[str, str, str, bool]] = []  # (role, vm, snapshot, children)
        self.created: list[tuple[str, str]] = []  # (role, vm)
        self.opened: list[str] = []
        self.duplicate_names: list[str] = []

    def _node(self, role: str, vm: str, spec: Spec) -> Any:
        name, age, kids = spec
        node = MagicMock()
        node.name = name
        node.createTime = datetime.now(UTC) - timedelta(days=age)
        node.state = "poweredOff"
        node.snapshot._moId = f"{vm}/{name}"

        def remove(removeChildren: bool) -> None:  # noqa: N803 - pyVmomi's keyword
            self.removed.append((role, vm, name, removeChildren))

        node.snapshot.RemoveSnapshot_Task.side_effect = remove
        node.childSnapshotList = [self._node(role, vm, k) for k in kids]
        return node

    def _vm(self, role: str, name: str) -> Any:
        vm = MagicMock()
        vm.name = name
        roots = [self._node(role, name, s) for s in self.vms[name]]
        if roots:
            vm.snapshot.rootSnapshotList = roots
        else:
            vm.snapshot = None

        def create(**_: object) -> None:
            self.created.append((role, name))

        vm.CreateSnapshot_Task.side_effect = create
        return vm

    @contextmanager
    def session(self, config: Any, role: SessionRole) -> Generator[Any]:
        self.opened.append(role.value)
        si = MagicMock()

        def view(*_: object) -> MagicMock:
            names = [*self.vms, *self.duplicate_names]
            return MagicMock(view=[self._vm(role.value, n) for n in names])

        si.RetrieveContent.return_value.viewManager.CreateContainerView.side_effect = view
        yield si
