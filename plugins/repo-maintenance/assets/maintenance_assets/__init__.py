"""The modules behind maintenance-assets.py, split by what each one knows (#98).

  errors      the exceptions main() turns into exit codes 3 and 4
  asset_list  what the plugin ships: each asset's source, target and the repos it applies to
  safe_write  writes that never follow or replace a symlink
  pins        `uses: action@ref` lines in workflows: normalizing and carrying over pins
  lock        maintenance/assets.lock: its format and the per-asset fingerprint
  catalog     the job table and open questions of MAINTENANCE.md, and append-jobs

Imported only by ../maintenance-assets.py, which runs from the plugin; nothing here is
copied into target repos.
"""
