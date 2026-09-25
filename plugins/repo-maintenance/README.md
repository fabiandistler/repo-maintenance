# repo-maintenance (ehemals roomba)

> Install: `claude plugin marketplace add fabiandistler/repo-maintenance`, dann
> `claude plugin install repo-maintenance@repo-maintenance`.
> Skill (`roomba-run`), Skript (`roomba-scan.sh`) und Branch-Praefix (`roomba/…`)
> heissen aus Kompatibilitaet vorerst weiter `roomba*`.

Wartungslaeufe fuer Repos. Pro Lauf genau ein faelliger Job aus dem Katalog in `ROOMBA.md`,
Ergebnis als Report oder als kleiner PR auf `roomba/<job>-<datum>`.

## Aufbau

```
roomba/
  skills/roomba-run/SKILL.md          Ablauf: Jobauswahl, Diff-Budget, PR, Status
  skills/roomba-run/references/jobs.md Job-Details und Belegpflichten
  assets/ROOMBA.template.md            Katalog, wird beim ersten Lauf ins Repo kopiert
  assets/roomba-scan.sh                deterministische Vorstufe (deps, exports, flaky)
  assets/ci/                           CI-Gate: GitHub Actions, Azure Pipelines, pre-commit
```

## Nutzung

`/roomba-run` im Repo. Fehlt `ROOMBA.md`, legt der erste Lauf Katalog, Scanner und die
fehlenden CI-Gates als Init-PR an und endet dort. Jeder weitere Lauf fuehrt genau einen
Job aus.

## Die Trennlinie

Ein Job gehoert nur dann in den Katalog, wenn nach dem Werkzeug noch eine Frage offen ist.

| Ebene | Wer entscheidet | Beispiele |
|---|---|---|
| CI-Gate (blockt) | Werkzeug | gitleaks, semgrep/bandit, ruff F401, lintr object_usage |
| Vorstufe (findet) | `roomba-scan.sh` | renv::vulns, oysteR, pip-audit, vulture, grep |
| Katalog (urteilt) | `roomba-run` | Breaking-Change-Risiko, Export wirklich tot, Doku-Drift |

Deshalb enthaelt der Katalog sechs statt der urspruenglich gedachten sieben Jobs:
`security-footguns` ist vollstaendig ins CI-Gate gewandert, und `dead-code` ist auf
`dead-exports` verengt - den Teil, den kein Linter ueber die Paketgrenze hinweg beurteilen kann.

## Katalog

| Job | Vorstufe | Output | Cooldown | Rest-Frage |
|---|---|---|---|---|
| `deps-audit` | ja | Report | 7d | Machen mich diese Updates kaputt? |
| `doc-drift` | nein | PR | 14d | Beschreibt die Doku noch, was der Code tut? |
| `dead-exports` | ja | PR | 14d | Ist dieser Export wirklich tot? |
| `error-edges` | nein | Report | 14d | Wo schluckt der Code einen Fehler still? |
| `test-flakiness` | ja | PR | 30d | Ist die Zeit-/Zufalls-/Netzabhaengigkeit Absicht? |
| `perf-quickwins` | nein | Report | 30d | Messbar langsam oder nur unschoen? |

Jobauswahl nach relativer Ueberfaelligkeit `(heute - zuletzt) / cooldown`, nicht nach
absolutem Datum - sonst belegt der 7-Tage-Job jeden Slot.

## Voraussetzungen

- `git`, `gh` (fuer PR-Anlage und die Skip-Regel bei offenen roomba-PRs)
- R-Projekte: `renv` + `curl` fuer `renv::vulns()`, optional `oysteR`, `lintr`
- Python-Projekte: `uv` / `uvx` fuer `pip-audit`, `ruff`, `vulture`, `bandit`

Fehlende Werkzeuge werden vom Scanner gemeldet, nicht verschwiegen.

## Herkunft und Abbaubedingung

Prompt-Idee Fabian Distler, 2026-09-01, verarbeitet mit dem Skill `idee-zu-artefakt`.

Stichtag 2026-12-01: weniger als vier Laeufe oder kein einziger gemergter roomba-PR ->
auf eine manuelle Checkliste zurueckbauen und dieses Plugin deinstallieren.
