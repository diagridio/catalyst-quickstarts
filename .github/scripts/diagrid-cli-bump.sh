#!/usr/bin/env bash
# Compare the pinned Diagrid CLI version with the latest release, and bump the
# pin when the release is newer.
#
# Usage: diagrid-cli-bump.sh [--version vX.Y.Z] [--write]
#
#   --version  Bump to this version instead of the latest release.
#   --write    Edit the files. Without it the script is a dry run: it prints
#              the decision and the diff it would apply, and changes nothing.
#
# The latest release is the default RELEASE_VERSION in the public installer,
# https://downloads.diagrid.io/cli/install.sh, which every CLI release updates.
#
# Under GitHub Actions it also writes current=, version= and newer=true|false
# to $GITHUB_OUTPUT.
set -euo pipefail

INSTALL_SH_URL="https://downloads.diagrid.io/cli/install.sh"
PIN_FILE=".github/diagrid-cli-version"
SEMVER='^v[0-9]+\.[0-9]+\.[0-9]+$'

# Every place that names the pinned version, as "file|text", where {v} stands
# for the version. Each text must appear at least once with the current pin,
# so a moved or reworded line fails the bump instead of being skipped. History
# comments such as "confirmed with CLI 1.119.0" in tools/qs-tester/ci/*.sh are
# deliberately not listed.
TARGETS=(
  "$PIN_FILE|{v}"
  "tools/qs-tester/README.md|RELEASE_VERSION=\"{v}\""
)

version=""
write=false
while [ $# -gt 0 ]; do
  case "$1" in
    --version) version="${2:-}"; shift 2 ;;
    --write) write=true; shift ;;
    -h|--help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "error: unknown argument: $1" >&2; exit 2 ;;
  esac
done

cd "$(git rev-parse --show-toplevel)"

output() {
  if [ -n "${GITHUB_OUTPUT:-}" ]; then echo "$1=$2" >> "$GITHUB_OUTPUT"; fi
}

current="$(tr -d '[:space:]' < "$PIN_FILE")"
if ! [[ "$current" =~ $SEMVER ]]; then
  echo "error: $PIN_FILE holds '$current', not a vX.Y.Z version" >&2
  exit 1
fi

if [ -z "$version" ]; then
  # Only the indented default assignment inside install.sh's
  # `if [ -z ${RELEASE_VERSION+x} ]` block matches; require exactly one.
  found="$(curl -fsSL "$INSTALL_SH_URL" \
    | grep -E '^[[:space:]]+RELEASE_VERSION="v[0-9]+\.[0-9]+\.[0-9]+"[[:space:]]*$' \
    | grep -Eo 'v[0-9]+\.[0-9]+\.[0-9]+' || true)"
  if [ "$(printf '%s' "$found" | grep -c .)" != 1 ]; then
    echo "error: expected one default RELEASE_VERSION in $INSTALL_SH_URL, found: '${found}'" >&2
    exit 1
  fi
  version="$found"
  echo "Latest release (default in $INSTALL_SH_URL): $version"
else
  echo "Requested version: $version"
fi

if ! [[ "$version" =~ $SEMVER ]]; then
  echo "error: '$version' is not a vX.Y.Z version (the leading v is required)" >&2
  exit 1
fi

echo "Pinned version ($PIN_FILE): $current"
output current "$current"
output version "$version"

newest="$(printf '%s\n%s\n' "${current#v}" "${version#v}" | sort -t. -k1,1n -k2,2n -k3,3n | tail -1)"
if [ "$version" = "$current" ] || [ "v$newest" != "$version" ]; then
  echo "Nothing to do: $version is not newer than the pin $current."
  output newer false
  exit 0
fi
echo "Bump: $current -> $version"
output newer true

scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT

for target in "${TARGETS[@]}"; do
  file="${target%%|*}"
  text="${target#*|}"
  old="${text//\{v\}/$current}"
  new="${text//\{v\}/$version}"
  count="$(grep -cF -- "$old" "$file" || true)"
  if [ "$count" -lt 1 ]; then
    echo "error: $file no longer contains '$old'; update TARGETS in $0" >&2
    exit 1
  fi
  edited="$scratch/$(echo "$file" | tr '/' '_')"
  OLD="$old" NEW="$new" perl -pe 's/\Q$ENV{OLD}\E/$ENV{NEW}/g' "$file" > "$edited"
  if $write; then
    cat "$edited" > "$file"
    echo "Edited $file ($count line(s))"
  else
    diff -u --label "a/$file" --label "b/$file" "$file" "$edited" || true
  fi
done

if ! $write; then
  echo "Dry run: no files changed. Re-run with --write to apply."
fi
