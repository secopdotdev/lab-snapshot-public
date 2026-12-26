"""Checks that keep the docs in step with the tool."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_rbac_names_the_role_privileges() -> None:
    text = _read(ROOT / "docs" / "rbac.md")
    for name in ("CreateSnapshot", "RevertToSnapshot", "RemoveSnapshot"):
        assert f"VirtualMachine.State.{name}" in text


def test_no_doc_mentions_a_confirm_flag() -> None:
    docs = [README, *sorted((ROOT / "docs" / "kb").glob("*.md"))]
    assert [str(p) for p in docs if "--confirm" in _read(p)] == []


def test_readme_names_only_real_commands() -> None:
    commands = set(re.findall(r"\blab-snapshot[ \t]+([a-z][\w-]*)", _read(README)))
    assert commands
    assert commands <= {"create", "list", "prune"}
