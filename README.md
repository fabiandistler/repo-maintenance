# repo-maintenance

Claude-Plugin-Marketplace (privat): Wartungslaeufe fuer Repos. Pro Lauf genau ein
faelliger Job aus dem Katalog in `MAINTENANCE.md`, Ergebnis als Report oder kleiner PR.

## Installation

```bash
claude plugin marketplace add fabiandistler/repo-maintenance
claude plugin install repo-maintenance@repo-maintenance
```

## Inhalt

- `plugins/repo-maintenance/` — das Plugin (siehe [Plugin-README](plugins/repo-maintenance/README.md))
- Skill: `maintenance-run` (`/maintenance-run` im Zielrepo)
- Scanner: `assets/maintenance-scan.sh`, Katalog-Template: `assets/MAINTENANCE.template.md`

Umbenannt von `roomba` → `repo-maintenance` (v0.1.0, reiner Move). Skill-, Skript- und
Branch-Namen (`roomba-run`, `roomba-scan.sh`, `roomba/<job>-<datum>`) blieben damals vorerst
unveraendert, damit existierende `ROOMBA.md`-Kataloge weiter funktionierten. Mit #5 (hard rename,
keine Compat-Aliase) sind auch diese in `maintenance-*` umbenannt (`maintenance-run`,
`maintenance-scan.sh`, `maintenance/<job>-<datum>`, `MAINTENANCE.md`, `maintenance-gate`).
Zielrepos stellen `MAINTENANCE.md`-Kataloge, `maintenance-gate.yml`-Workflows und den
Branch-Praefix manuell um.
