# Asset fingerprint history

The asset-drift job does not recognize a copy that equals an *older* plugin
version. `maintenance/assets.lock` stores only the hash of the copy the
bootstrap or the last `update` wrote. A copy written before a repo had a lock
row is classified only against the current plugin. It is `unlocked` when it
matches the current plugin (pins aside). Otherwise it is `unknown` and goes to
the report, never to an overwrite.

## Why this is out of scope

The proposed fix ships a generated file of historical fingerprints
(`source`, `plugin_sha`, `sha256`) built from this repo's git history. A test
keeps that file current, and the generator follows the `roomba-*` to
`maintenance-*` rename. With that file, `check` could report an old unchanged
copy as `outdated` instead of `unknown`.

That is permanent machinery for a problem that only ever shrinks:

- Every repo bootstrapped since the lock exists has rows from the start.
- Every `update` writes rows. So a pre-lock repo leaves this state for good
  after one manual pass: compare each `unknown` copy with the plugin source
  (`diff -u`, which the asset-drift report already contains), take the plugin's
  version by hand where nothing local was lost, then let `update` write the
  rows.
- The pin-normalized hash for `assets/ci/` already keeps Dependabot bumps out
  of this case. What remains is plugin changes between a repo's bootstrap and
  its first lock row.

The manual pass is bounded: one review per pre-lock repo, once. The generated
history would need upkeep on every asset change. The guard that stops an
`unknown` copy from being overwritten stays correct either way. It only costs a
report line, never a lost local edit.

When this was decided (2026-11-07), a code search found one pre-lock target
repo.

## When to reconsider

Reopen if pre-lock repos are numerous enough that the one-time manual pass
costs more than generating and testing the history file. One example is a batch
of repos bootstrapped before the lock that cannot be reviewed one by one.

## Prior requests

- #91: "asset-drift: recognize pre-lock copies that equal an older plugin
  version (per-asset fingerprint history)"
