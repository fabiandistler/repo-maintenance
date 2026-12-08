#!/usr/bin/env bash
# maintenance-scan-update-automation.sh - has_dependabot_config, has_update_automation and
# pip_audit_requirements, sourced by maintenance-scan.sh for deps-audit. They live in a file
# of their own to keep the scanner under the token limit of the check-file-tokens hook.
#
# bats-exempt: sourced library, not run on its own; its tests are
# test/maintenance-scan-deps-audit.bats and test/maintenance-scan-pip-audit.bats in the
# repo-maintenance plugin repo.

# Both Dependabot file extensions (#102).
has_dependabot_config() { [ -f .github/dependabot.yml ] || [ -f .github/dependabot.yaml ]; }
# has_update_automation - true if Renovate or Dependabot is configured: every
# repository config location Renovate reads (docs.renovatebot.com,
# configuration-options; checked 2026-11-06), the "renovate" key in
# package.json, and Dependabot's config.
has_update_automation() {
  has_dependabot_config && return 0
  local f
  for f in renovate.json renovate.jsonc renovate.json5 \
    .github/renovate.json .github/renovate.jsonc .github/renovate.json5 \
    .gitlab/renovate.json .gitlab/renovate.jsonc .gitlab/renovate.json5 \
    .renovaterc .renovaterc.json .renovaterc.jsonc .renovaterc.json5; do
    [ -f "$f" ] && return 0
  done
  # Bash-only match: deps-audit's Automation check needs no tools (see bare_path in the tests).
  local re='"renovate"[[:space:]]*:'
  [ -f package.json ] && [[ $(<package.json) =~ $re ]]
}

# pip_audit_requirements - pip-audit on requirements.txt. pip-audit exits 1 on findings and
# on errors alike (#318), so its JSON report, not its exit code, tells them apart: no report
# is [blocked] after a network error, else [not checked].
pip_audit_requirements() {
  local report status errors vulns skipped
  errors="$(mktemp)" || {
    not_checked "pip-audit" "mktemp failed - no temp file for the pip-audit error"
    return
  }
  report="$(uvx pip-audit -r requirements.txt --format json 2>"$errors")"
  status=$?
  cat "$errors"
  # requests, pip and uv wordings for an unreachable PyPI, OSV or package index.
  local net='Max retries exceeded|ConnectionError|Failed to establish|Name or service not known|Temporary failure in name resolution|timed out|SSLError|Could not fetch URL|Failed to fetch|error sending request|dns error'
  if [[ $report == '{"dependencies": '* ]]; then
    printf '%s\n' "$report"
    vulns="$(grep -o '{"id": ' <<<"$report" | grep -c .)"
    if [ "$vulns" -eq 0 ]; then
      echo "pip-audit: no known vulnerabilities in requirements.txt"
    else
      echo "pip-audit: $vulns known vulnerabilities in requirements.txt (JSON report above)"
    fi
    # A dependency pip-audit could not audit, e.g. one not on PyPI, carries a skip_reason.
    skipped="$(grep -o '"skip_reason": ' <<<"$report" | grep -c .)"
    [ "$skipped" -eq 0 ] ||
      not_checked "pip-audit" "$skipped dependencies skipped (skip_reason in the JSON report above)"
  elif grep -Eq "$net" "$errors"; then
    blocked "pip-audit" "unreachable - PyPI, OSV or package index (pip-audit error above)"
  else
    [ -n "$report" ] && printf '%s\n' "$report"
    not_checked "pip-audit" "no report - pip-audit exited $status (error above)"
  fi
  rm -f -- "${errors:?}"
}
