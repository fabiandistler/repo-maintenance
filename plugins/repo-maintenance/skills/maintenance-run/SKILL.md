---
name: maintenance-run
description: >-
  Fuehrt in einem Repo genau EINEN faelligen Wartungsjob aus dem Katalog in MAINTENANCE.md aus
  und liefert das Ergebnis als Report oder als kleinen PR auf einem maintenance-Branch zurueck.
  Waehlt den Job nach relativer Ueberfaelligkeit, haelt den Diff unter 300 Zeilen und aendert
  nie Verhalten. Legt MAINTENANCE.md, den Scanner und das CI-Gate an, wenn das Repo sie noch nicht hat.
  Nutze diesen Skill bei "maintenance", "Maintenance-Lauf", "Wartungslauf", "MAINTENANCE.md",
  "naechster faelliger Wartungsjob", "Repo-Hygiene", "Wartungsjob ausfuehren" - und wenn ein
  Scheduled Task einen Wartungslauf fuer ein Repo anstoesst. Nicht fuer Ad-hoc-Reviews eines
  Branches oder PRs verwenden.
---

# maintenance-run

Ein Lauf = ein Job = ein PR. Alles andere ist ein Fehler dieses Skills.

## Abgrenzung: was gehoert ueberhaupt in den Katalog

Ein Job gehoert nur dann hierher, wenn nach dem Werkzeug noch eine Frage offen ist.
Findet ein Linter oder Scanner das Problem vollstaendig, gehoert es ins CI-Gate, nicht
in einen Agentenlauf - ein Job, der bei gruenem CI nichts findet, verbrennt nur
Rotationsslots.

| Ebene | Wer | Beispiele |
|---|---|---|
| CI-Gate (blockt) | Werkzeug | gitleaks, semgrep/bandit, ruff F401, lintr object_usage |
| Vorstufe (findet) | `maintenance-scan.sh` | renv::vulns, oysteR, pip-audit, vulture, grep-Kandidaten |
| Katalog (urteilt) | dieser Skill | Breaking-Change-Risiko, Export wirklich tot, Doku-Drift, Fehlerraender |

Kommt der Wunsch auf, einen Job aufzunehmen, den ein Werkzeug abschliessend beantwortet:
ablehnen und stattdessen die CI-Regel vorschlagen.

## Vorbedingungen - bei Verstoss abbrechen und melden

1. Git-Repo, Working Tree sauber, auf dem Default-Branch, `git fetch` gelaufen.
2. Baseline erfasst: `R CMD check` bzw. `pytest` VOR dem Lauf. Status notieren.
   Rote oder fehlende Baseline -> nur Report-Jobs, keine Codeaenderung.
3. `MAINTENANCE.md` existiert. Wenn nicht: Bootstrap (siehe unten) und HIER ENDEN.

## Bootstrap (nur wenn MAINTENANCE.md fehlt)

Branch `maintenance/init-<YYYY-MM-DD>`, ein PR, dann Ende. Katalog-Setup ist kein Wartungslauf.

```bash
cp "${CLAUDE_PLUGIN_ROOT}/assets/MAINTENANCE.template.md" ./MAINTENANCE.md
mkdir -p scripts && cp "${CLAUDE_PLUGIN_ROOT}/assets/maintenance-scan.sh" scripts/
chmod +x scripts/maintenance-scan.sh
```

CI-Gate dazulegen, aber nur was fehlt - vorhandene Gates nicht ueberschreiben:

- GitHub Actions -> `${CLAUDE_PLUGIN_ROOT}/assets/ci/github-maintenance-gate.yml` nach `.github/workflows/`
- Azure Pipelines -> `${CLAUDE_PLUGIN_ROOT}/assets/ci/azure-maintenance-gate.yml` in die Repo-Wurzel
- pre-commit -> `${CLAUDE_PLUGIN_ROOT}/assets/ci/pre-commit-config.yaml` nach `.pre-commit-config.yaml`

Im PR-Text auflisten, welche Gates schon existierten und deshalb unangetastet blieben.

## Schritt 1 - Job waehlen

Aus der Job-Tabelle in MAINTENANCE.md:

```
score = (heute - zuletzt_gelaufen) / cooldown_tage
```

- `zuletzt_gelaufen = -` -> Score unendlich.
- Hoechster Score gewinnt, Gleichstand nach Katalogreihenfolge.
- Score < 1 -> nicht faellig.
- Jobs mit offenem maintenance-PR ueberspringen:
  `gh pr list --state open --search "head:maintenance/"`. Sie gelten als in Arbeit.
- Kein Job faellig -> melden und enden. Ein Lauf ohne faelligen Job ist ein
  erfolgreicher Lauf, kein Anlass, etwas zu suchen.

Niemals den absolut aeltesten Job nehmen: ein 7-Tage-Job wuerde sonst jeden Slot belegen.

## Schritt 2 - Job ausfuehren

Job-Details, Belegpflichten und Abbruchkriterien stehen in
`references/jobs.md`. Diese Datei vor der Ausfuehrung lesen.

Hat der Job eine Vorstufe, diese zuerst laufen lassen und NICHT selbst suchen:

```bash
scripts/maintenance-scan.sh <job>
```

## Schritt 3 - Diff-Budget

Ueber 300 Zeilen Diff wird nicht geliefert. Wertvollste Teilmenge umsetzen, Rest unter
*Backlog* in MAINTENANCE.md. Ein grosser Wartungs-PR wird nicht gelesen und damit nicht gemergt.

## Schritt 4 - Verhalten verifizieren

Bei jedem PR mit Codeaenderung `R CMD check` bzw. `pytest` erneut laufen lassen. Status muss
identisch zur Baseline sein. Abweichung -> Aenderung verwerfen, Befund als Report liefern.

## Schritt 5 - PR und Statusfortschreibung

Branch `maintenance/<job>-<YYYY-MM-DD>`, ein PR, auch bei reinen Report-Jobs. Inhalt:

1. Aenderung bzw. Report unter `maintenance/reports/<YYYY-MM-DD>-<job>.md`
2. Fortschreibung in MAINTENANCE.md: `Zuletzt gelaufen` des Jobs, Statusblock, Zeile in der
   Lauf-Historie

Kein Commit auf den Default-Branch. Der Cooldown greift erst mit dem Merge - bewusst so;
die Skip-Regel in Schritt 1 faengt den liegengebliebenen PR ab.

PR-Text: Job, Befunde mit Beleg, was geaendert wurde und was bewusst nicht,
Baseline-Status vorher/nachher, Diff-Zeilen.

## Schritt 6 - Abschluss melden

Genau diese fuenf Zeilen:

```
Job:            <name> (Score <x.xx>, Cooldown <n>d)
Uebersprungen:  <jobs mit offenem PR oder Score < 1>
Ergebnis:       <n Befunde, davon m im PR>
PR:             <url oder "kein PR - nur Report">
Naechster Job:  <name> (faellig ab <datum>)
```

## Was dieser Skill nicht tut

- Mehrere Jobs pro Lauf.
- Verhalten aendern, um einen Befund zu beheben.
- Befunde melden, fuer die es keinen Beleg gibt.
- Scanner nachbauen, die im CI-Gate bereits laufen.
- Auf den Default-Branch committen.

## Herkunft und Abbaubedingung

Quelle: Prompt-Idee Fabian Distler, 2026-09-01, verarbeitet mit `idee-zu-artefakt`.

Stichtag 2026-12-01: weniger als vier Laeufe oder kein einziger gemergter maintenance-PR ->
Mechanismus greift nicht. Auf eine manuelle Checkliste zurueckbauen und dieses Plugin
deinstallieren. Ein Wartungsagent, dessen PRs liegen bleiben, erzeugt nur Rauschen.
