"""The action pins of a workflow: `uses: <action>@<ref>  # vX` lines. The pins belong to
the target repo and its Dependabot, so the lock hashes workflows without them and `update`
carries the repo's pins over into the plugin's version."""

from __future__ import annotations

import re

# `uses: owner/repo/path@ref  # v1.2.3`, as a step's first key or below `- name:`.
USES = re.compile(
    r"(?P<lead>\s*(?:-\s+)?uses:\s+)(?P<action>[^\s@#'\"]+)@(?P<ref>[^\s#'\"]+)(?P<comment>\s+#.*)?"
)
PIN_PLACEHOLDER = "<pin>"


def pinned_use(line: str) -> re.Match[str] | None:
    """The `uses:` match of a workflow line that pins a remote action; local (`./`) and
    `docker://` uses are not pins the repo's Dependabot moves."""
    use = USES.fullmatch(line.rstrip("\r\n"))
    if use and not use["action"].startswith(("./", "docker://")):
        return use
    return None


def repin(line: str, use: re.Match[str], ref_and_comment: str) -> str:
    ending = line[len(line.rstrip("\r\n")) :]
    return f"{use['lead']}{use['action']}@{ref_and_comment}{ending}"


def repo_pins(content: bytes) -> dict[str, dict[str, str]]:
    """action -> {ref: trailing comment} for every pinned `uses:` in a workflow."""
    pins: dict[str, dict[str, str]] = {}
    for line in content.decode("utf-8").splitlines():
        if use := pinned_use(line):
            pins.setdefault(use["action"], {}).setdefault(
                use["ref"], use["comment"] or ""
            )
    return pins


def with_repo_pins(plugin_content: bytes, pins: dict[str, dict[str, str]]) -> bytes:
    """The plugin's workflow with the repo's pin of each action the repo already pins once;
    an action new to the repo keeps the plugin's pin."""
    lines = []
    for line in plugin_content.decode("utf-8").splitlines(keepends=True):
        use = pinned_use(line)
        if use and use["action"] in pins:
            ((ref, comment),) = pins[use["action"]].items()
            line = repin(line, use, ref + comment)
        lines.append(line)
    return "".join(lines).encode("utf-8")
