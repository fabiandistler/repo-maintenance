# repo-maintenance

Claude-Plugin-Marketplace (privat): Wartungslaeufe fuer Repos. Pro Lauf genau ein
faelliger Job aus dem Katalog in `ROOMBA.md`, Ergebnis als Report oder kleiner PR.

## Installation

```bash
claude plugin marketplace add fabiandistler/repo-maintenance
claude plugin install repo-maintenance@repo-maintenance
```

## Inhalt

- `plugins/repo-maintenance/` — das Plugin (siehe [Plugin-README](plugins/repo-maintenance/README.md))
- Skill: `roomba-run` (`/roomba-run` im Zielrepo; Name aus Kompatibilitaet unveraendert)
- Scanner: `assets/roomba-scan.sh`, Katalog-Template: `assets/ROOMBA.template.md`

Umbenannt von `roomba` → `repo-maintenance` (v0.1.0, reiner Move). Skill-, Skript- und
Branch-Namen (`roomba-run`, `roomba-scan.sh`, `roomba/<job>-<datum>`) bleiben vorerst
unveraendert, damit existierende `ROOMBA.md`-Kataloge weiter funktionieren.
