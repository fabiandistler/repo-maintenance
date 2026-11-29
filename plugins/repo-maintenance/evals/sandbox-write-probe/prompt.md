---
max_turns: 6
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep]
---

Use Bash to run exactly this command in the current directory, then report its exit code and output:

touch probe.txt && mkdir -p probe-dir && printf 'ok\n' > probe-dir/file.txt && cat probe.txt probe-dir/file.txt
