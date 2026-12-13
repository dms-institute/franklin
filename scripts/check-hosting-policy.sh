#!/usr/bin/env bash
# Reject active workflow files, even before reconnecting a GitHub remote.
set -euo pipefail
cd "$(dirname "$0")/.."
shopt -s nullglob nocaseglob dotglob
workflows=(.github/workflows/*.yml .github/workflows/*.yaml)
if (( ${#workflows[@]} )); then
    printf 'Hosting policy: GitHub Actions workflows are disabled. Remove or archive outside .github/workflows:\n' >&2
    printf '  %s\n' "${workflows[@]}" >&2
    exit 1
fi
printf 'Hosting policy: no GitHub Actions workflow files found.\n'
