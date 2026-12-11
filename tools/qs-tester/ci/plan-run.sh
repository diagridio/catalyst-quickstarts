#!/usr/bin/env bash
# Decide which e2e legs this run of e2e-quickstarts.yml provisions.
#
# Writes to $GITHUB_OUTPUT:
#   canonical  JSON matrix for the `e2e` job ([] for none)
#   agents     JSON matrix for the `e2e-agents` job ([] for none)
#   blocked    empty, or the reason `e2e-summary` must fail without any leg
#              having run
#
#   schedule           every canonical leg and the nightly agent suites
#   workflow_dispatch  the `language`, `api` and `suites` inputs, as before
#   pull_request       the legs the changed paths select (ci/select_suites.py)
#
# Reads: EVENT, GITHUB_REPOSITORY, GITHUB_OUTPUT, GITHUB_STEP_SUMMARY,
#        RUNNER_TEMP, OWNER_ALLOWED, and per event:
#        pull_request       GH_TOKEN, PR_NUMBER, HEAD_REPO, PR_AUTHOR,
#                           HAS_<SECRET> ("true"/"false") per secret name
#        workflow_dispatch  IN_LANGUAGE, IN_API, IN_SUITES
set -euo pipefail

cd "$(dirname "$0")/.."

output() { printf '%s=%s\n' "$1" "$2" >> "$GITHUB_OUTPUT"; }
summary() { printf '%s\n' "$@" >> "$GITHUB_STEP_SUMMARY"; }
list_suites() { python3 ci/list-suites.py "$@"; }

finish() {
  # $1 canonical matrix, $2 agents matrix, $3 blocked reason
  output canonical "$1"
  output agents "$2"
  output blocked "${3:-}"
  summary "" "### Legs" ""
  if [ "$1" = "[]" ] && [ "$2" = "[]" ]; then
    summary "No Diagrid project is provisioned for this run."
  else
    summary "| Leg | Runs |" "|---|---|"
    jq -r '.[] | "| e2e / \(.lang) | \(.apis) |"' <<<"$1" >> "$GITHUB_STEP_SUMMARY"
    jq -r '.[] | "| e2e / agents-\(.name) | \(.suite) |"' <<<"$2" >> "$GITHUB_STEP_SUMMARY"
  fi
  echo "canonical=$1"
  echo "agents=$2"
}

summary "## e2e plan (${EVENT})"

if [ "${OWNER_ALLOWED:-false}" != true ]; then
  summary "This repository is not one of the owners the e2e suites run for."
  finish '[]' '[]'
  exit 0
fi

case "$EVENT" in
  schedule)
    finish "$(list_suites --matrix canonical)" "$(list_suites --matrix agent --nightly)"
    ;;

  workflow_dispatch)
    agents="$(list_suites --matrix agent)"
    if [ -z "${IN_SUITES:-}" ]; then
      canonical="$(list_suites --matrix canonical --language "${IN_LANGUAGE:-all}" --api "${IN_API:-all}")"
    else
      # Naming agent suites runs only those, and no canonical leg.
      canonical='[]'
      if ! printf '%s' "$IN_SUITES" | grep -Eq '^[a-z0-9-]+(,[a-z0-9-]+)*$'; then
        echo "::error::The suites input must be comma-separated suite names with no spaces, e.g. crewai,adk (got: $IN_SUITES)"
        exit 1
      fi
      registered="$(jq -r 'map(.name) | join(", ")' <<<"$agents")"
      unknown="$(jq -nr --argjson all "$agents" --arg want "$IN_SUITES" \
        '($want | split(",")) - ($all | map(.name)) | join(", ")')"
      if [ -n "$unknown" ]; then
        echo "::error::Unknown agent suite(s): $unknown. Registered: $registered"
        exit 1
      fi
      agents="$(jq -c --arg want "$IN_SUITES" \
        '[.[] | select(.name as $n | ($want | split(",")) | index($n))]' <<<"$agents")"
    fi
    finish "$canonical" "$agents"
    ;;

  pull_request)
    files="$RUNNER_TEMP/changed-files.txt"
    # A rename lists both names: the old path's suite may depend on it too.
    gh api --paginate "repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER/files?per_page=100" \
      --jq '.[] | .filename, (.previous_filename // empty)' > "$files"
    # The API lists at most 3000 files. Past that the list is incomplete, so
    # take the wide set rather than trust it.
    if [ "$(wc -l < "$files")" -ge 3000 ]; then
      selection="$(list_suites --select-wide)"
      summary "The pull request changes 3000 or more files, so it runs the wide set."
    else
      selection="$(list_suites --select "$files")"
      summary "| Changed path | Selects |" "|---|---|"
      jq -r '.reasons[] | "| `\(.path)` | \(.effect) |"' <<<"$selection" >> "$GITHUB_STEP_SUMMARY"
    fi
    canonical="$(jq -c .canonical <<<"$selection")"
    agents="$(jq -c .agents <<<"$selection")"

    if [ "$canonical" = "[]" ] && [ "$agents" = "[]" ]; then
      finish '[]' '[]'
      exit 0
    fi

    # A pull request from a fork gets no secrets, and running its code with
    # them (pull_request_target) would hand them to whoever opened it. Skip,
    # say so, and let the nightly run catch what this one could not.
    if [ "${HEAD_REPO:-}" != "$GITHUB_REPOSITORY" ]; then
      msg="This pull request comes from a fork, which gets no secrets, so its e2e legs were not run. A maintainer can push the branch to this repository to run them."
      echo "::warning::$msg"
      summary "" "$msg" "" "Legs it would have run:" ""
      jq -r '.canonical[] | "- e2e / \(.lang): \(.apis)"' <<<"$selection" >> "$GITHUB_STEP_SUMMARY"
      jq -r '.agents[] | "- e2e / agents-\(.name)"' <<<"$selection" >> "$GITHUB_STEP_SUMMARY"
      finish '[]' '[]'
      exit 0
    fi

    # Every secret a selected leg reads must be present before anything is
    # provisioned. A Dependabot pull request reads Dependabot secrets, not the
    # repository's Actions secrets.
    missing=()
    while IFS= read -r name; do
      [ -n "$name" ] || continue
      var="HAS_$name"
      if [ "${!var:-false}" != true ]; then
        missing+=("$name")
      fi
    done < <(jq -r '.secrets[]' <<<"$selection")
    if [ "${#missing[@]}" -gt 0 ]; then
      list="$(IFS=,; printf '%s' "${missing[*]}" | sed 's/,/, /g')"
      if [ "${PR_AUTHOR:-}" = "dependabot[bot]" ]; then
        msg="Dependabot pull requests only receive Dependabot secrets, and these are missing: $list. A repository admin must add them under Settings > Secrets and variables > Dependabot. Then re-run this workflow."
      else
        msg="These secrets are not available to this run: $list. Nothing was provisioned."
      fi
      echo "::error::$msg"
      summary "" "**Blocked:** $msg"
      finish '[]' '[]' "$msg"
      exit 0
    fi

    finish "$canonical" "$agents"
    ;;

  *)
    echo "::error::Unexpected event $EVENT"
    exit 1
    ;;
esac
