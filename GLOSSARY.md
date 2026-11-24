# Repo maintenance

The plugin keeps target repos healthy: a catalogue of recurring maintenance jobs,
and a CI gate that blocks what a tool can decide on its own.

## Language

**instruction file**:
A file a coding agent loads as trusted guidance without a human approving it each time.
_Avoid_: prompt file, config file

**invisible character**:
A code point that renders without a visible glyph and so can carry text a reviewer does not see.
_Avoid_: hidden character, zero-width character (names only one subset)

**gate**:
A CI job that blocks a pull request on a question a tool decides on its own.
_Avoid_: check (names any CI step), guard

**guard**:
A test that pins the shape of a gate or workflow, so a change that weakens it turns red.
_Avoid_: gate, lint

**test gap**:
A behavior no test pins, shown by a surviving mutant that is not an equivalent mutant.
_Avoid_: real survivor, coverage gap (names lines never run, not behavior never asserted)

**test theme**:
A group of test gaps that one new test would close.
_Avoid_: finding group, cluster
