#!/usr/bin/env bash
# Set the version of the library and the web app: see RELEASING.md.
#   scripts/set-version.sh 0.2.0
set -euo pipefail
cd "$(dirname "$0")/.."
v="${1:?usage: scripts/set-version.sh VERSION}"
v="${v#v}"
if ! [[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "a version is three numbers, like 0.2.0" >&2
  exit 1
fi
sed -i "0,/^version = \".*\"$/s//version = \"$v\"/" pyproject.toml
(cd web && npm version "$v" --no-git-tag-version --allow-same-version >/dev/null)
scripts/check-version.sh "$v"
