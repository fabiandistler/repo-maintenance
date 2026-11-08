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
