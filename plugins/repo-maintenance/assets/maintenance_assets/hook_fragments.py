"""The prek-hooks fragments against a repo's .pre-commit-config.yaml: hooks that a fragment
defines and the config lacks or defines differently (#211).

Report-only: no verb writes the config. `rev:` is never compared, because `prek update`
owns the revs; it sits on the repo entry, outside every hook stanza.

Line-based and standard library only. setup-hooks.sh concatenates the fragments verbatim,
so a hook stanza is its `- id:` line and the lines indented deeper below it, keyed by the
`- repo:` entry above it and the hook id. Comments, blank lines and indentation are not
compared; a hand-reformatted stanza (flow style, reordered keys) reads as changed.

A fragment applies to a repo when the config runs at least one of its hooks under the same
repo entry, as setup-hooks.sh picked it: an R repo is not told it lacks ruff, and a
builtin-base repo is not told it lacks the compat base.
"""

from __future__ import annotations

import re
from pathlib import Path

HOOK_CONFIG = ".pre-commit-config.yaml"
FRAGMENTS = "skills/prek-hooks/references/fragments"  # relative to the plugin root

REPO_ENTRY = re.compile(r"\s*-\s+repo:\s*(\S+)")
HOOK_ENTRY = re.compile(r"(\s*)-\s+id:\s*(\S+)")

HookKey = tuple[str, str]  # (repo entry, hook id)
Stanza = tuple[str, ...]  # its lines, stripped, without comments and blank lines


def hook_stanzas(text: str) -> dict[HookKey, list[Stanza]]:
    """Every hook stanza in a config or fragment, by repo entry and hook id."""
    stanzas: dict[HookKey, list[Stanza]] = {}
    repo: str | None = None
    open_stanza: tuple[HookKey, int, list[str]] | None = None  # key, dash indent, lines

    def close() -> None:
        if open_stanza:
            key, _, lines = open_stanza
            stanzas.setdefault(key, []).append(tuple(lines))

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if open_stanza and indent > open_stanza[1]:
            open_stanza[2].append(stripped)
            continue
        close()
        open_stanza = None
        if repo_entry := REPO_ENTRY.match(line):
            repo = repo_entry[1].strip("'\"")
        elif repo and (hook := HOOK_ENTRY.match(line)):
            open_stanza = ((repo, hook[2].strip("'\"")), len(hook[1]), [stripped])
    close()
    return stanzas


def configured_hooks(root: Path) -> dict[HookKey, list[Stanza]]:
    """The hook stanzas of the repo's hook config; none without the file."""
    config = root / HOOK_CONFIG
    if not config.is_file():
        return {}
    return hook_stanzas(config.read_text(encoding="utf-8"))


def hook_drift(root: Path, plugin_root: Path) -> list[str]:
    """One finding per hook of an applying fragment that the config lacks or changed."""
    configured = configured_hooks(root)
    findings = []
    for fragment in sorted((plugin_root / FRAGMENTS).glob("*.yaml")):
        source = fragment.relative_to(plugin_root).as_posix()
        wanted = hook_stanzas(fragment.read_text(encoding="utf-8"))
        if not configured.keys() & wanted.keys():
            continue
        for (repo, hook_id), (stanza, *_) in wanted.items():
            here = configured.get((repo, hook_id))
            if here is None:
                findings.append(
                    f"missing-hook {hook_id} from {source}: {HOOK_CONFIG} lacks it under "
                    "the fragment's repo entry"
                )
            elif stanza not in here:
                findings.append(
                    f"changed-hook {hook_id} from {source}: {HOOK_CONFIG} defines it "
                    "differently (rev aside)"
                )
    return findings
