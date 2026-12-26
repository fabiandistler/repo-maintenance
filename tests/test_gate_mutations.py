"""Breaks the gates on purpose and asserts that their guard notices (#200).

Each mutation is a `(file, old, new)` replacement from the hand run in #170 (G..), for a
later gate (L.., D.., C..) or for this repo's own gate (O..). It is applied to a temporary
copy of the gate files and of their guards (tests/test_gate_template.py,
tests/test_gate_licenses.py, tests/test_gate_shape.py, tests/test_gate_one_job.py), the
copied guards run against it, and at least one of their tests must fail. An `old` that no longer
occurs exactly once fails here instead of being skipped: rewrite the mutation together
with the gate. No `old` holds an action ref, the zizmor version or a ruff or bandit
version, so a pin bump never breaks this file.

Run: python3 -m unittest tests/test_gate_mutations.py
"""

from __future__ import annotations

import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The guards the mutations must turn red.
GUARDS = [
    "tests/test_gate_template.py",
    "tests/test_gate_licenses.py",
    "tests/test_gate_shape.py",
    "tests/test_gate_one_job.py",
]
CI = "plugins/repo-maintenance/assets/ci"
GATE = f"{CI}/github-maintenance-gate.yml"
DEPS = f"{CI}/github-deps-audit.yml"
EOL = f"{CI}/github-python-eol.yml"
NEW_DEPS = f"{CI}/github-new-deps.yml"
LICENSES = f"{CI}/github-licenses.yml"
AZURE = f"{CI}/azure-maintenance-gate.yml"
OWN = ".github/workflows/maintenance-gate.yml"
PYTHON_HOOKS = (
    "plugins/repo-maintenance/skills/prek-hooks/references/fragments/python.yaml"
)
SECRETS_HOOKS = (
    "plugins/repo-maintenance/skills/prek-hooks/references/fragments/secrets.yaml"
)
OWN_HOOKS = ".pre-commit-config.yaml"
# What the guard reads.
FILES = [
    *GUARDS,
    "plugins/repo-maintenance/skills/maintenance-run/references/bootstrap.md",
    GATE,
    DEPS,
    EOL,
    NEW_DEPS,
    LICENSES,
    AZURE,
    OWN,
    PYTHON_HOOKS,
    SECRETS_HOOKS,
    OWN_HOOKS,
]

UNICODE = "python3 scripts/maintenance-instruction-unicode.py"
BLOCKING_AUDIT = "run: uv audit --locked --preview-features audit-command\n"

MUTATIONS: dict[str, tuple[str, str, str]] = {
    # Red before #200 already.
    "G07 setup-uv SHA -> tag": (
        GATE,
        "uses: astral-sh/setup-uv@",
        "uses: astral-sh/setup-uv@v10.4.2 #",
    ),
    "G08 zizmor: drop version": (GATE, "          version: ", "          # version: "),
    "G13 drop step instruction-unicode": (
        GATE,
        "      - name: invisible characters in instruction files\n",
        "      - name: invisible characters (off)\n",
    ),
    "G18 report step: || true": (DEPS, '|| [ "$?" -eq 1 ]', "|| true"),
    # Survivors of #170.
    "G01 disable step gitleaks": (
        GATE,
        "      - name: gitleaks\n        if: ${{ !cancelled() }}\n",
        "      - name: gitleaks\n        if: false\n",
    ),
    "G01b gate job: if: false": (
        GATE,
        "  maintenance-gate:\n    runs-on",
        "  maintenance-gate:\n    if: false\n    runs-on",
    ),
    "G03 drop pull_request": (GATE, "on:\n  pull_request:\n  push:", "on:\n  push:"),
    "G04 push branches -> release": (
        GATE,
        "    branches: [main, master]",
        "    branches: [release]",
    ),
    "G09 zizmor continue-on-error": (
        GATE,
        "      - name: zizmor\n",
        "      - name: zizmor\n        continue-on-error: true\n",
    ),
    "G10 zizmor min-severity high": (
        GATE,
        "min-severity: medium",
        "min-severity: high",
    ),
    "G11 gitleaks continue-on-error": (
        GATE,
        "      - name: gitleaks\n",
        "      - name: gitleaks\n        continue-on-error: true\n",
    ),
    "G12 unicode: || true": (GATE, f"run: {UNICODE}", f"run: {UNICODE} || true"),
    "G14 ruff: || true": (GATE, " check .\n", " check . || true\n"),
    "G15 bandit -> echo": (GATE, "run: uvx bandit@", "run: echo bandit # "),
    "G16 r-lint quit(status = 0)": (GATE, "quit(status = 1)", "quit(status = 0)"),
    "G17 security-events: write": (
        GATE,
        "      actions: read # private repos only\n",
        "      actions: read # private repos only\n      security-events: write\n",
    ),
    "G19 deps-audit blocking: || true": (
        DEPS,
        BLOCKING_AUDIT,
        BLOCKING_AUDIT.replace("\n", " || true\n"),
    ),
    "G20 deps-audit blocking: drop --locked": (
        DEPS,
        BLOCKING_AUDIT,
        BLOCKING_AUDIT.replace("--locked ", ""),
    ),
    "G21 deps-audit paths -> README.md": (
        DEPS,
        'paths: ["uv.lock", "pyproject.toml"]',
        'paths: ["README.md"]',
    ),
    "G22 deps-audit contents: write": (
        DEPS,
        "permissions:\n  contents: read",
        "permissions:\n  contents: write",
    ),
    "G24 python-eol --mode report": (EOL, "--mode block", "--mode report"),
    "G25 python-eol drop pull_request": (
        EOL,
        'on:\n  pull_request:\n    paths: ["pyproject.toml", ".python-version"]\n',
        "on:\n",
    ),
    "G27 Azure gitleaks --exit-code 0": (AZURE, "--exit-code 1", "--exit-code 0"),
    "G28 Azure lintr quit(status = 0)": (AZURE, "quit(status = 1)", "quit(status = 0)"),
    "G29 Azure ruff + bandit: drop set -e": (
        AZURE,
        "      set -e\n      if [ -f pyproject.toml ]",
        "      if [ -f pyproject.toml ]",
    ),
    "G30 Azure pr branches -> release": (
        AZURE,
        "pr:\n  branches:\n    include: [main, master]",
        "pr:\n  branches:\n    include: [release]",
    ),
    "G31 Azure unicode: || true": (
        AZURE,
        f"- script: {UNICODE}",
        f"- script: {UNICODE} || true",
    ),
    # Beyond #170.
    "Azure gitleaks continueOnError": (
        AZURE,
        '    displayName: "gitleaks (Secrets)"',
        '    displayName: "gitleaks (Secrets)"\n    continueOnError: true',
    ),
    "Azure lintr condition: false": (
        AZURE,
        '    displayName: "lintr (R)"',
        '    displayName: "lintr (R)"\n    condition: false',
    ),
    "python-eol blocking step: if: false": (
        EOL,
        "        if: github.event_name == 'pull_request'\n",
        "        if: false\n",
    ),
    "new-deps job write-all": (
        NEW_DEPS,
        "permissions:\n  contents: read",
        "permissions: write-all",
    ),
    # #425: the licenses gate.
    "L01 licenses policy -> network-copyleft": (
        LICENSES,
        "--policy weak-copyleft",
        "--policy network-copyleft",
    ),
    "L02 licenses check: || true": (
        LICENSES,
        "--no-fail-on-unknown\n",
        "--no-fail-on-unknown || true\n",
    ),
    "L03 licenses blocking step: if: false": (
        LICENSES,
        "      - name: GPL / AGPL dependencies (blocking)\n",
        "      - name: GPL / AGPL dependencies (blocking)\n        if: false\n",
    ),
    "L04 licenses blocking step continue-on-error": (
        LICENSES,
        "      - name: GPL / AGPL dependencies (blocking)\n",
        "      - name: GPL / AGPL dependencies (blocking)\n        continue-on-error: true\n",
    ),
    "L05 licenses paths -> README.md": (
        LICENSES,
        'paths: ["pyproject.toml", "uv.lock"]',
        'paths: ["README.md"]',
    ),
    "L06 licenses drop pull_request": (
        LICENSES,
        'on:\n  pull_request:\n    paths: ["pyproject.toml", "uv.lock"]\n',
        "on:\n  workflow_dispatch:\n",
    ),
    "L07 licenses install with dev group": (
        LICENSES,
        " --no-default-groups",
        "",
    ),
    "L08 licenses drop job": (LICENSES, "  licenses:\n", "  licenses-off:\n"),
    "L09 licenses contents: write": (
        LICENSES,
        "permissions:\n  contents: read",
        "permissions:\n  contents: write",
    ),
    "L10 licenses check -> analyze": (
        LICENSES,
        "--policy weak-copyleft check",
        "--policy weak-copyleft analyze",
    ),
    # #426: the deptry step of the licenses gate.
    "Y01 deptry step removed": (
        LICENSES,
        "      - name: missing / unused dependencies (blocking)\n",
        "      - name: missing / unused dependencies (removed)\n",
    ),
    "Y02 deptry step: if: false": (
        LICENSES,
        "      - name: missing / unused dependencies (blocking)\n",
        "      - name: missing / unused dependencies (blocking)\n        if: false\n",
    ),
    "Y03 deptry step continue-on-error": (
        LICENSES,
        "      - name: missing / unused dependencies (blocking)\n",
        (
            "      - name: missing / unused dependencies (blocking)\n"
            "        continue-on-error: true\n"
        ),
    ),
    "Y04 deptry: tolerate every finding": (
        LICENSES,
        """all(.[]; .error.code == "DEP003")""",
        "true",
    ),
    "Y05 deptry: || true": (
        LICENSES,
        """== "DEP003")' "$RUNNER_TEMP/deptry.json"\n""",
        """== "DEP003")' "$RUNNER_TEMP/deptry.json" || true\n""",
    ),
    "Y06 deptry: ignore DEP001 on the command line": (
        LICENSES,
        "--github-warning-errors DEP003\n",
        "--github-warning-errors DEP003 --ignore DEP001\n",
    ),
    "Y07 deptry: unpinned": (LICENSES, "--with deptry==", "--with deptry>="),
    "Y08 deptry: outside the project's environment": (
        LICENSES,
        "uv run --no-sync --with deptry==",
        "uvx --from deptry==",
    ),
    # #459: one job; a red check does not skip the later ones.
    **{
        f"C01 {step}: skipped after a failure": (
            GATE,
            f"      - name: {step}\n        if: ${{{{ !cancelled()",
            f"      - name: {step}\n        if: ${{{{ success()",
        )
        for step in (
            "gitleaks",
            "invisible characters in instruction files",
            "set up uv",
            "ruff (default rules + project config)",
            "bandit",
            "set up R",
            "install lintr and the package",
            "lintr",
        )
    },
    "C02 ruff: only hashFiles in its if:": (
        GATE,
        (
            "      - name: ruff (default rules + project config)\n"
            "        if: ${{ !cancelled() && hashFiles("
        ),
        (
            "      - name: ruff (default rules + project config)\n"
            "        if: ${{ hashFiles("
        ),
    ),
    "C03 lintr before the other checks": (
        GATE,
        "      - name: zizmor\n",
        (
            "      - name: lintr\n        if: ${{ !cancelled() }}\n"
            "        run: Rscript -e 'lintr::lint_package()'\n"
            "      - name: zizmor\n"
        ),
    ),
    "C04 checkout: shallow": (GATE, "fetch-depth: 0", "fetch-depth: 1"),
    "C05 checkout: keeps credentials": (
        GATE,
        "          fetch-depth: 0\n          persist-credentials: false",
        "          fetch-depth: 0\n          persist-credentials: true",
    ),
    "C06 unicode step uses an action": (
        GATE,
        "        run: python3 scripts/maintenance-instruction-unicode.py\n",
        "        uses: someone/unicode-check@v1\n",
    ),
    "C07 gate job pull-requests: write": (
        GATE,
        "      pull-requests: read\n",
        "      pull-requests: write\n",
    ),
    # This repo's own gate.
    "O01 disable job secrets": (
        OWN,
        "  secrets:\n    runs-on",
        "  secrets:\n    if: false\n    runs-on",
    ),
    "O02 gitleaks continue-on-error": (
        OWN,
        "      - name: gitleaks\n",
        "      - name: gitleaks\n        continue-on-error: true\n",
    ),
    "O03 unicode: || true": (
        OWN,
        "--include docs/agents/target-repo-maintenance-routine.md\n",
        "--include docs/agents/target-repo-maintenance-routine.md || true\n",
    ),
    "O04 drop pull_request": (OWN, "on:\n  pull_request:\n  push:", "on:\n  push:"),
    "O05 push branches -> release": (
        OWN,
        "    branches: [main]",
        "    branches: [release]",
    ),
    "O06 baseline: || true": (
        OWN,
        "run: scripts/maintenance-baseline.sh",
        "run: scripts/maintenance-baseline.sh || true",
    ),
    "O07 drop job hooks": (OWN, "  hooks:\n", "  hooks-off:\n"),
    "O08 secrets pull-requests: write": (
        OWN,
        "      pull-requests: read\n",
        "      pull-requests: write\n",
    ),
    "O09 prek: || true": (
        OWN,
        "--show-diff-on-failure",
        "--show-diff-on-failure || true",
    ),
    # #263: ruff and bandit pins.
    "P01 ruff: unpinned": (GATE, "uvx ruff@", "uvx ruff "),
    "P02 bandit: Azure differs": (AZURE, "uvx bandit@", "uvx bandit@9"),
    "P03 ruff hook rev differs": (
        PYTHON_HOOKS,
        "ruff-pre-commit\n    rev: v",
        "ruff-pre-commit\n    rev: v9",
    ),
    # #435: the shipped ruff is not older than this repo's own hook.
    "P04 own ruff hook ahead of the shipped pin": (
        OWN_HOOKS,
        "ruff-pre-commit\n    rev: v",
        "ruff-pre-commit\n    rev: v9",
    ),
    # #377: Azure gitleaks download.
    "D01 Azure gitleaks curl without -f": (AZURE, "curl -fsSL -o", "curl -sSL -o"),
    "D02 Azure uv install curl without -f": (AZURE, "curl -LsSf", "curl -LsS"),
    "D03 Azure gitleaks: drop the SHA-256 check": (
        AZURE,
        '      echo "${sha256}  $dir/$tarball" | sha256sum -c -\n',
        "",
    ),
    "D04 Azure gitleaks: latest release": (
        AZURE,
        "releases/download/v${version}/${tarball}",
        "releases/latest/download/gitleaks_linux_x64.tar.gz",
    ),
    "D05 Azure gitleaks hook rev differs": (
        SECRETS_HOOKS,
        "gitleaks/gitleaks\n    rev: v",
        "gitleaks/gitleaks\n    rev: v9",
    ),
}


def run_guard(root: Path, name: str) -> unittest.TestResult:
    """Loads the guards copied under ROOT (their ROOT is then the copy) and runs them."""
    result = unittest.TestResult()
    for n, guard in enumerate(GUARDS):
        spec = importlib.util.spec_from_file_location(
            f"_gate_guard_{name}_{n}", root / guard
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module  # dataclasses look their module up there
        try:
            spec.loader.exec_module(module)
        finally:
            del sys.modules[spec.name]
        unittest.defaultTestLoader.loadTestsFromModule(module).run(result)
    return result


class GateMutations(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        for path in FILES:
            (self.tmp / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, self.tmp / path)

    def test_the_unmutated_copy_is_green(self):
        result = run_guard(self.tmp, "clean")
        self.assertTrue(result.testsRun)
        # A guard that starts reading a file missing from FILES errors here:
        # extend FILES together with the guards.
        self.assertEqual(
            result.failures + result.errors,
            [],
            "the unmutated copy must pass; if a guard reads a new file, add it to FILES",
        )

    def test_every_mutation_turns_the_guard_red(self):
        for i, (label, (path, old, new)) in enumerate(MUTATIONS.items()):
            with self.subTest(mutation=label):
                original = (ROOT / path).read_text(encoding="utf-8")
                self.assertEqual(
                    original.count(old),
                    1,
                    f"{label}: {old!r} must occur once in {path}",
                )
                target = self.tmp / path
                target.write_text(original.replace(old, new), encoding="utf-8")
                try:
                    result = run_guard(self.tmp, str(i))
                finally:
                    target.write_text(original, encoding="utf-8")
                self.assertTrue(
                    result.failures or result.errors, f"{label} survives the guard"
                )


if __name__ == "__main__":
    unittest.main()
