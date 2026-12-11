#!/usr/bin/env bash
# Wait until this job may hold a Diagrid project.
#
# Every job that provisions a project is named "e2e / <leg>". Across ALL
# in-progress runs of the workflow (nightly, manual dispatches and every pull
# request), those jobs are ranked by start time, and a job goes ahead only when
# fewer than E2E_PROJECT_SLOTS jobs started before it. So at most that many
# projects exist at once, however many runs are in flight, and nothing is ever
# cancelled to enforce it: a job that has to wait just waits.
#
# A workflow-level concurrency group cannot do this. GitHub keeps one pending
# run per group and cancels the rest, so pull requests cancelled each other.
#
# Ranking by start time cannot deadlock: a job that started earlier never waits
# on one that started later, so the earliest waiting job is always next.
#
# Reads:  GH_TOKEN (actions: read), GITHUB_REPOSITORY, GITHUB_RUN_ID,
#         RUNNER_NAME, WORKFLOW_FILE, E2E_PROJECT_SLOTS (default 2),
#         JOB_ID (optional; this job's id, which is its check run id)
set -euo pipefail

SLOTS="${E2E_PROJECT_SLOTS:-2}"
WORKFLOW_FILE="${WORKFLOW_FILE:-e2e-quickstarts.yml}"
POLL_SECONDS="${POLL_SECONDS:-60}"
RETRY_SECONDS="${RETRY_SECONDS:-10}"
TAB="$(printf '\t')"

# `gh api` with three attempts. Fails if all three fail.
api() {
  local out attempt
  for attempt in 1 2 3; do
    if out="$(gh api "$@")"; then
      printf '%s' "$out"
      return 0
    fi
    echo "gh api $* failed (attempt $attempt of 3)" >&2
    [ "$attempt" = 3 ] || sleep "$RETRY_SECONDS"
  done
  return 1
}

# All in-progress "e2e / " jobs of this workflow, one per line, tab-separated:
# started_at, job id, run id, runner name. Oldest first; the job id breaks ties
# between jobs that started in the same second. Fails if any request fails:
# a list missing one run could hand out a slot that run's legs hold.
#
# Runs are listed in both states: a run reports "queued" while any of its jobs
# is still queued (a matrix leg held back by max-parallel, say), even though
# other jobs in it are already running.
list_jobs() {
  local runs="" lines="" run status out
  for status in in_progress queued; do
    out="$(api --paginate "repos/$GITHUB_REPOSITORY/actions/workflows/$WORKFLOW_FILE/runs?status=$status&per_page=100" \
      --jq '.workflow_runs[].id')" || return 1
    runs="$runs $out"
  done
  for run in $runs; do
    out="$(api --paginate "repos/$GITHUB_REPOSITORY/actions/runs/$run/jobs?filter=latest&per_page=100" \
      --jq '.jobs[]
            | select(.status == "in_progress" and (.name | startswith("e2e / ")))
            | [.started_at, .id, .run_id, (.runner_name // "")] | @tsv')" || return 1
    [ -z "$out" ] || lines+="$out"$'\n'
  done
  printf '%s' "$lines" | sort -t "$TAB" -k1,1 -k2,2n
}

waited=0
while true; do
  # Fail closed: without a complete list there is no safe answer.
  if ! jobs="$(list_jobs)"; then
    echo "::error::Could not list the e2e jobs of $WORKFLOW_FILE, so no project slot was taken. Nothing was provisioned."
    exit 1
  fi
  # Find this job: by its id when the workflow passed one, otherwise by run id
  # and runner name, which is unique among running jobs.
  rank="$(awk -F "$TAB" -v id="${JOB_ID:-}" -v run="$GITHUB_RUN_ID" -v runner="${RUNNER_NAME:-}" '
    (id != "" && $2 == id) || (id == "" && $3 == run && $4 == runner) {
      print NR - 1; found = 1; exit
    }
    END { if (!found) print -1 }' <<<"$jobs")"

  if [ "$rank" -ge 0 ] && [ "$rank" -lt "$SLOTS" ]; then
    echo "Project slot granted after ${waited}s (position $rank, $SLOTS slots)."
    exit 0
  fi
  if [ "$rank" -lt 0 ]; then
    # A job that never finds itself would otherwise wait out the step timeout.
    missing=$((${missing:-0} + 1))
    if [ "$missing" -ge 10 ]; then
      echo "::error::This job never appeared among the in-progress e2e jobs of $WORKFLOW_FILE, so it cannot take a slot. Nothing was provisioned."
      exit 1
    fi
    echo "This job is not listed as in progress yet; checking again in ${POLL_SECONDS}s."
  else
    echo "$rank e2e job(s) started before this one and hold or wait for the $SLOTS project slots:"
    head -n "$rank" <<<"$jobs" | awk -F "$TAB" '{ print "  job " $2 " in run " $3 " (started " $1 ")" }'
  fi
  sleep "$POLL_SECONDS"
  waited=$((waited + POLL_SECONDS))
done
