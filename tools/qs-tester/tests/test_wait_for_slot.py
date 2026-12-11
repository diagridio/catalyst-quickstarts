"""ci/wait-for-slot.sh against a stub `gh`.

The stub answers from a JSON file instead of GitHub: for each request it
prints what `gh api ... --jq` would have printed, or fails if the request is
listed as failing. Every request is logged, so a test can check that both
listings paginate.
"""

import json
import os
import stat
import subprocess
from pathlib import Path

HARNESS = Path(__file__).resolve().parents[1]
SCRIPT = HARNESS / "ci" / "wait-for-slot.sh"

STUB = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["STUB_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
fixture = json.load(open(os.environ["STUB_FIXTURE"]))
path = next(a for a in args if a.startswith("repos/"))
for key in fixture.get("fail", []):
    if key in path:
        sys.stderr.write("HTTP 502\n")
        sys.exit(1)
for key, text in fixture["answers"].items():
    if key in path:
        sys.stdout.write(text)
        sys.exit(0)
sys.exit(0)
'''


def job(started, job_id, run_id, runner="r"):
    return f"{started}\t{job_id}\t{run_id}\t{runner}\n"


def run_script(tmp_path, fixture, job_id="11", run_id="1", timeout=30):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(STUB)
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "fixture.json").write_text(json.dumps(fixture))
    env = dict(
        os.environ,
        PATH=f"{bin_dir}:{os.environ['PATH']}",
        STUB_LOG=str(tmp_path / "log"),
        STUB_FIXTURE=str(tmp_path / "fixture.json"),
        GITHUB_REPOSITORY="o/r",
        GITHUB_RUN_ID=run_id,
        JOB_ID=job_id,
        E2E_PROJECT_SLOTS="2",
        POLL_SECONDS="0",
        RETRY_SECONDS="0",
    )
    result = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True,
                            text=True, timeout=timeout)
    return result, (tmp_path / "log").read_text().splitlines()


def test_a_job_with_a_free_slot_goes_ahead(tmp_path):
    fixture = {"answers": {
        "status=in_progress": "1\n2\n",
        "status=queued": "",
        "runs/1/jobs": job("2026-01-01T00:00:05Z", 11, 1),
        "runs/2/jobs": job("2026-01-01T00:00:01Z", 21, 2),
    }}
    result, _ = run_script(tmp_path, fixture)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "position 1" in result.stdout


def test_both_listings_paginate(tmp_path):
    fixture = {"answers": {"status=in_progress": "1\n", "status=queued": "",
                           "runs/1/jobs": job("2026-01-01T00:00:05Z", 11, 1)}}
    result, log = run_script(tmp_path, fixture)
    assert result.returncode == 0
    calls = [json.loads(line) for line in log]
    assert len(calls) == 3  # in_progress runs, queued runs, run 1's jobs
    assert all("--paginate" in call for call in calls), calls


def test_runs_from_a_queued_run_count(tmp_path):
    # Two older jobs in a run that reports "queued" hold both slots; the
    # script must keep waiting, so it is cut off by the stub never changing.
    fixture = {"answers": {
        "status=in_progress": "1\n",
        "status=queued": "2\n",
        "runs/1/jobs": job("2026-01-01T00:00:09Z", 11, 1),
        "runs/2/jobs": job("2026-01-01T00:00:01Z", 21, 2) + job("2026-01-01T00:00:02Z", 22, 2),
    }}
    try:
        run_script(tmp_path, fixture, timeout=3)
    except subprocess.TimeoutExpired as waited:
        out = waited.stdout or b""
        out = out.decode() if isinstance(out, bytes) else out
        assert "2 e2e job(s) started before this one" in out
    else:
        raise AssertionError("the script took a slot both older jobs hold")


def test_a_failed_run_listing_fails_closed(tmp_path):
    # If the failing listing were dropped, job 11 would be first and go ahead.
    fixture = {"fail": ["status=queued"], "answers": {
        "status=in_progress": "1\n",
        "runs/1/jobs": job("2026-01-01T00:00:05Z", 11, 1),
    }}
    result, log = run_script(tmp_path, fixture)
    assert result.returncode != 0
    assert "slot granted" not in result.stdout
    assert "no project slot was taken" in result.stdout
    assert sum("status=queued" in line for line in log) == 3  # retried


def test_a_failed_job_listing_fails_closed(tmp_path):
    fixture = {"fail": ["runs/2/jobs"], "answers": {
        "status=in_progress": "1\n2\n",
        "status=queued": "",
        "runs/1/jobs": job("2026-01-01T00:00:05Z", 11, 1),
    }}
    result, _ = run_script(tmp_path, fixture)
    assert result.returncode != 0
    assert "slot granted" not in result.stdout


def test_a_job_that_never_appears_gives_up(tmp_path):
    fixture = {"answers": {"status=in_progress": "", "status=queued": ""}}
    result, _ = run_script(tmp_path, fixture)
    assert result.returncode != 0
    assert "never appeared" in result.stdout
