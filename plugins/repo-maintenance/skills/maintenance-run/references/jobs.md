# Job-Details

Sechs Jobs. Jeder hat eine Rest-Frage, die kein Werkzeug beantwortet - sonst waere er
ein CI-Gate. Fuer jeden Job gilt: Befund ohne Beleg wird nicht berichtet.

---

## 1 - deps-audit  (Vorstufe: ja, Output: Report, Cooldown 7d)

**Rest-Frage:** Machen mich diese Updates kaputt?

`scripts/maintenance-scan.sh deps-audit` liefert veraltete und verwundbare Pakete
(`renv::vulns()` gegen die Posit-PM-API, `oysteR`, `old.packages()`,
`uv pip list --outdated`, `pip-audit`).

Pro Eintrag ergaenzen:

- Breaking-Change-Risiko - NEWS.md bzw. Changelog **gelesen**, nicht geraten. Quelle nennen.
- Betroffene Aufrufstellen im Repo (`git grep`).
- Migrationsaufwand grob.
- Empfehlung: `jetzt` / `mit naechstem Feature` / `lassen`.

Ist weder Renovate noch Dependabot konfiguriert, das als eigene Empfehlung aufnehmen:
der reine Update-Teil gehoert dorthin, nicht in einen Agentenlauf.

**Nicht tun:** Versionen anheben. Dieser Job liefert nur den Report.

---

## 2 - doc-drift  (Vorstufe: nein, Output: PR, Cooldown 14d)

**Rest-Frage:** Beschreibt die Doku noch, was der Code tut?

README, Vignetten, roxygen2-Bloecke, Docstrings gegen tatsaechliches Verhalten:
Argumentnamen, Defaults, Rueckgabetypen, Beispiele die nicht mehr laufen.

Belegen durch **Ausfuehren** der Beispiele, nicht durch Lesen. In R:
`devtools::run_examples()`, Vignetten bauen. In Python: doctest bzw. Codebloecke ausfuehren.

**Nur Doku wird angefasst, nie Code.** Ein Code-Fix zur Rettung der Doku ist eine
Verhaltensaenderung - der Befund wandert dann in den Report statt in den PR.

---

## 3 - dead-exports  (Vorstufe: ja, Output: PR, Cooldown 14d)

**Rest-Frage:** Ist dieser Export ueber die Paketgrenze hinweg wirklich tot?

Lokale ungenutzte Variablen und Imports sind Sache des CI-Gates (`ruff F401/F841`,
`lintr::object_usage_linter`). Dieser Job behandelt nur den Rest: exportierte Funktionen,
die kein Linter beurteilen kann, weil die Nutzung ausserhalb der Datei liegt.

`scripts/maintenance-scan.sh dead-exports` liefert Kandidaten (NAMESPACE bzw. `__all__` gegen
Referenzen in tests/, vignettes/, inst/, man/).

Jeden Kandidaten einzeln belegen, bevor er faellt:

- `git grep -n <name>` ueber das ganze Repo
- NAMESPACE / `__all__` / re-exports
- Vignetten, Tests, `inst/`, Beispiele
- Reverse-Dependencies (`tools::dependsOnPkgs`, bei internen Paketen: Konsumenten-Repos)
- `git log -S<name>` - kuerzlich hinzugefuegt heisst vermutlich Absicht, nicht streichen
- dynamische Aufrufe: `do.call`, `getExportedValue`, `match.fun`, `getattr`, Registry-Muster

Ohne Beleg keine Streichung. Nachweis pro Streichung in den PR-Text.

**Abbruch:** Keine Testsuite oder rote Baseline -> Report statt PR.

---

## 4 - error-edges  (Vorstufe: nein, Output: Report, Cooldown 14d)

**Rest-Frage:** Wo schluckt der Code einen Fehler, den jemand sehen muesste?

API- und IO-Raender ohne Fehlerbehandlung oder mit stillem Schlucken:

- `try(..., silent = TRUE)` ohne Auswertung des Ergebnisses
- leeres `except:` / `except Exception: pass`
- unbehandelte HTTP-Statuscodes, fehlendes `stop_for_status()`
- Dateizugriff ohne Existenz- oder Rechtepruefung
- `warning()` statt `stop()` an Stellen, an denen weitergerechnet wird

Report mit Datei/Zeile, Auswirkung im Fehlerfall, Vorschlag.

**Kein PR** - jede Korrektur aendert Verhalten.

---

## 5 - test-flakiness  (Vorstufe: ja, Output: PR, Cooldown 30d)

**Rest-Frage:** Ist diese Zeit-/Zufalls-/Netzabhaengigkeit im Test Absicht?

`scripts/maintenance-scan.sh test-flakiness` liefert Kandidaten per grep (Sys.time, sample ohne
set.seed, sleep, echte HTTP-Calls) samt Gegenprobe auf gesetzte Seeds.

Nur die Quelle des Nichtdeterminismus ersetzen:

- Zufall -> `withr::local_seed()`, `set.seed()` im Test, fester Seed in pytest-Fixture
- Zeit -> eingefrorene Zeit, injizierter Clock, Fixture-Datum
- Netz -> `httptest2`/`vcr`, `responses`/`respx`, lokale Fixture

**Assertions bleiben unveraendert.** Ein Test, der danach etwas anderes prueft, ist kein Fix,
sondern ein neuer Test - und gehoert nicht in diesen PR.

---

## 6 - perf-quickwins  (Vorstufe: nein, Output: Report, Cooldown 30d)

**Rest-Frage:** Ist das messbar langsam oder sieht es nur unschoen aus?

N+1-Muster und Kopier-Orgien. In R besonders:

- `rbind`/`cbind` in Schleifen statt `rbindlist` / Vorallokation
- `data.frame`-Kopien statt `data.table`-Referenzsemantik (`:=`, `set()`)
- `for` ueber Zeilen statt vektorisierter Operation oder `by`-Gruppierung
- wiederholte `merge`/`join` in Schleifen statt eines Joins mit Key

In Python: Query in der Schleife, `pd.concat` in der Schleife, `.apply` wo vektorisiert geht.

Jede Behauptung braucht eine **Messung** (`bench::mark`, `system.time`, `timeit`) oder
mindestens ein Komplexitaetsargument mit Groessenordnung. "Wirkt langsam" ist kein Befund
und kommt nicht in den Report.

**Kein PR** - Performance-Aenderungen sind Verhaltensaenderungen, bis sie gemessen sind.
