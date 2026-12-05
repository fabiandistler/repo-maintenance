"""Relative links in the repo's Markdown resolve, and published anchors stay (#255).

Every relative link or image in a tracked Markdown file must name a tracked path, and its
`#anchor`, if any, must be a heading (GitHub's slug) or an explicit `<a id>` in the
target. PUBLISHED lists the anchors that readers and other repos reach from outside this
repo's links; each must stay. Renaming one of those headings needs an `<a id="old-slug">`
next to the new heading, the redirect a Markdown page can carry.

Run: python3 -m unittest tests/test_docs_links.py
"""

from __future__ import annotations

import functools
import re
import subprocess
import unittest
from pathlib import Path
from urllib.parse import unquote

from tests.asset_support import ROOT

PLUGIN_README = "plugins/repo-maintenance/README.md"
# Anchors reached from outside this repo's own links, with who reaches them.
PUBLISHED = {
    "README.md": {
        "quick-start": "the repository's entry point for new users",
    },
    PLUGIN_README: {
        "quick-start": "the plugin's entry point, one quick start per mode",
        "maintenance-runs": "the root README's mode table",
        "git-hooks-only": "the root README's mode table",
        "exit-codes": 'every script\'s --help: "## Exit codes" in the plugin README',
    },
    "docs/agents/weekly-maintenance-routine.md": {
        "prompt": "the scheduled routine, which reads its prompt from this heading",
    },
    "docs/agents/target-repo-maintenance-routine.md": {
        "prompt": "the target-repo routines, which read their prompt from this heading",
    },
}
FENCE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1", re.MULTILINE | re.DOTALL)
CODE_SPAN = re.compile(r"`[^`\n]*`")
LINK = re.compile(r"!?\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t#]*$", re.MULTILINE)
EXPLICIT_ANCHOR = re.compile(r"<a\s+(?:id|name)=\"([^\"]+)\"")


@functools.cache
def tracked() -> frozenset[str]:
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, check=True
    ).stdout
    return frozenset(out.splitlines())


def doc_files() -> list[str]:
    # The vendored Bats docs are not ours.
    return sorted(
        name
        for name in tracked()
        if name.endswith(".md") and not name.startswith("test/bats/")
    )


def prose(text: str) -> str:
    """The text without code blocks and code spans, which hold no links."""
    return CODE_SPAN.sub("", FENCE.sub("", text))


def slug(heading: str) -> str:
    """GitHub's anchor for a heading: the rendered text, lowercased, punctuation dropped."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading).replace("`", "")
    text = re.sub(r"[^\w\- ]", "", text.strip().lower())
    return text.replace(" ", "-")


@functools.cache
def anchors(name: str) -> frozenset[str]:
    text = (ROOT / name).read_text(encoding="utf-8")
    found: set[str] = set(EXPLICIT_ANCHOR.findall(text))
    seen: dict[str, int] = {}
    for heading in HEADING.findall(FENCE.sub("", text)):
        base = slug(heading)
        count = seen.get(base, 0)
        seen[base] = count + 1
        found.add(base if count == 0 else f"{base}-{count}")
    return frozenset(found)


def resolve(source: str, target: str) -> str:
    """The repo path a relative link target points to, normalised."""
    parts: list[str] = []
    for part in (Path(source).parent / target).as_posix().split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                raise AssertionError(f"{source}: {target} leaves the repository")
            parts.pop()
        else:
            parts.append(part)
    return "/".join(parts)


def is_tracked(path: str) -> bool:
    return path in tracked() or any(name.startswith(f"{path}/") for name in tracked())


class RelativeLinks(unittest.TestCase):
    def test_links_resolve(self):
        checked = 0
        for source in doc_files():
            text = prose((ROOT / source).read_text(encoding="utf-8"))
            for target in LINK.findall(text):
                if re.match(r"^[a-z][a-z0-9+.-]*:", target):
                    continue
                path, _, anchor = unquote(target).partition("#")
                resolved = resolve(source, path) if path else source
                checked += 1
                with self.subTest(source=source, link=target):
                    self.assertTrue(
                        is_tracked(resolved), f"{source}: {target} is not tracked"
                    )
                    if anchor and resolved.endswith(".md"):
                        self.assertTrue(
                            anchor in anchors(resolved),
                            f"{source}: no heading or <a id> for {target}",
                        )
        self.assertGreater(checked, 0, "no relative links found")


class PublishedAnchors(unittest.TestCase):
    def test_published_anchors_stay(self):
        for name, published in PUBLISHED.items():
            for anchor, reached_by in published.items():
                with self.subTest(file=name, anchor=anchor):
                    self.assertTrue(
                        anchor in anchors(name),
                        f"{name}#{anchor} is reached by {reached_by}; keep the heading "
                        f'or add <a id="{anchor}"></a> next to its new name',
                    )


if __name__ == "__main__":
    unittest.main()
