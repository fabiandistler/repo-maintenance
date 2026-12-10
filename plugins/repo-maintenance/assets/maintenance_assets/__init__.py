"""The modules behind maintenance-assets.py and maintenance-runs.py, one per topic (#98).

  errors      the exceptions main() turns into exit codes 3 and 4
  repo        the target repo's top level, from Git (#321)
  asset_list  what the plugin ships: each asset's source, target and the repos it applies to;
              the plugin's root and commit (Plugin)
  safe_write  writes that never follow or replace a symlink
  pins        `uses: action@ref` lines in workflows: normalizing and carrying over pins
  lock        the asset lock: copy, check and update the assets a repo carries against
              maintenance/assets.lock, and the per-asset fingerprint (#346)
  catalog     the job table and open questions of MAINTENANCE.md, and append-jobs
  runs        maintenance/runs/: the run record format and the score per job (#90)
  migrate     the one-time move of a catalog's per-run fields into run records
  hook_fragments  the hook config against the prek-hooks fragments, report-only (#211)

Imported only by ../maintenance-assets.py and ../maintenance-runs.py, which run from the
plugin; nothing here is copied into target repos.
"""
