# qs-tester

End-to-end tests for the `workflow`, `state`, `pubsub` and `invocation`
quickstarts, and for the agent-family ones registered in `variables/suites.py`
(`agents/langgraph`, `agents/crewai`, `agents/deepagents`,
`agents/claude-agents`, `agents/adk`, `agents/openai-agents`,
`agents/pydantic-ai`, `agents/strands`, `agents/mastra`, `agents/goose`,
`agents/langchaingo/enterprise-identity`,
`agents/langgraph/enterprise-identity`, `agents/langgraphjs/enterprise-identity`,
`agents/microsoft-dotnet`, `agents/microsoft-dotnet/enterprise-identity`,
`agents/spring-ai/crash-recovery`, `agents/spring-ai/enterprise-identity`,
`agents/spring-ai/event-planner`), built on
[Robot Framework](https://robotframework.org/). The tests run the *actual*
commands each quickstart's README documents and assert the responses and log output
that README promises, so drift between the docs, the code, and Diagrid is caught
automatically.

## Layout

- `resources/process.resource` — background process lifecycle and PID-tree teardown.
  `Stop Process Tree` is not idempotent: calling it against a process that has
  already exited raises (`PermissionError`/`EPERM` on Darwin, surfacing through
  Robot's `Process` library) instead of doing nothing. This was discovered twice
  during implementation, which is why every call site wraps it in
  `Run Keyword And Ignore Error` — see `Stop Quickstart` in `catalyst.resource`
  and `Clean Up Quickstart` in `agents/langgraph/tests/quickstart.robot`. Do the
  same in any new teardown keyword that calls it directly.
- `resources/catalyst.resource` — `diagrid dev run` launch, stop, readiness markers.
- `resources/quickstart.resource` — build, health polling, HTTP assertions.
- `resources/tests/` — the harness's own tests. `smoke.robot` covers the
  process-teardown keywords, `keywords.robot` covers the keywords the
  agent-family suites depend on against `echo_server.py`, `readiness.robot`
  covers the invocation readiness gate against `flaky_server.py`, and
  `teardown.robot` covers the two Stop Quickstart paths that release nothing.
  `keywords.robot` also covers the Diagrid-attach gate. None need credentials, they run in seconds, and
  CI's `lint` job runs the whole directory on every PR — run them locally too
  when you touch
  `process.resource`, `catalyst.resource` or either gate.
- `variables/quickstarts.py` — the per-(API, language) table. **Everything in it is
  transcribed from a README.** Change a README, change this file.
- `docsync/check_readme_sync.py` — asserts the two stay in agreement.
- `docsync/check_skill_docs.py` — the same discipline applied to the
  `add-quickstart-e2e-test` skill: `diagrid` commands the skill's own SKILL.md
  and `references/` show have to be traceable to a quickstart README. Two rules,
  each with its own reach, not one rule applied twice: a candidate that names at
  least one flag and holds no `<...>`/`{...}` placeholder must match a documented
  command verbatim, and separately every `--flag` any candidate names must appear
  in a documented command for the same CLI object. A *flagless* mention
  (`diagrid login`, a bare `diagrid dev run`) is covered by neither — it names
  nothing that could go stale — and a block tagged `illustrative` is exempt from
  both. The module docstring spells out the exemptions and the one known hole.
  It exists because the skill's examples went stale the moment the provisioning
  flags changed and nobody noticed — prose that nobody checks is prose that
  drifts. Needs no credentials, and CI's `lint` job runs it on every PR,
  including one that touches only the skill directory.
- `ci/` — Diagrid project lifecycle scripts.
- `variables/suites.py` — the registry of every suite. The lint dryrun, the CI
  agents matrix and doc-sync all read it, so registering a suite is one row here
  rather than three edits in the workflow.
- `variables/agents_<name>.py` — one per agent-family quickstart, holding that
  quickstart's documented command sequence verbatim. The file name is the
  manifest row's `data` key: the quickstart's path below `agents/` with every
  `/` and `-` replaced by `_`, so `agents/spring-ai/event-planner` is
  `variables/agents_spring_ai_event_planner.py`.
- `ci/list-suites.py` — reads the manifest for CI (`--paths`, `--matrix agent`,
  `--matrix canonical`, `--select <changed-files>`, `--validate`,
  `--row <suite>`).
- `ci/select_suites.py` — maps a pull request's changed paths onto the legs it
  needs. See "Which legs a pull request runs" below.
- `ci/plan-run.sh` — the workflow's `plan` job: picks the legs for a nightly,
  a dispatch or a pull request.
- `ci/wait-for-slot.sh` — holds a leg until fewer than `E2E_PROJECT_SLOTS` (2)
  legs, across every run of the workflow, started before it, so pull request
  runs and the nightly share the project cap without cancelling each other.
- `ci/check_mutation.py` — the mutation check's verdict: did the mutated run fail
  on the assertion the mutation broke, or on something else? See "Running an
  agent-family suite locally" below.
- `ci/project-name.sh`, `ci/login.sh` — the ephemeral name, and the API-key login.

Each suite lives next to the quickstarts it tests: `state/tests/quickstart.robot`,
`pubsub/tests/quickstart.robot`, and so on. Each canonical suite has four tests
tagged `csharp`, `java`, `javascript`, `python`. Agent-family suites (see "Two
kinds of quickstart" below) have one test each, except `agents/langgraph` and
`agents/microsoft-dotnet`, which have a second, crash-recovery test. Each lives
in `<quickstart-dir>/tests/quickstart.robot` — wherever the quickstart itself
lives. That is not a fixed depth: `agents/langgraph/tests/quickstart.robot` is
two segments below the repository root and
`agents/spring-ai/event-planner/tests/quickstart.robot` is three.

## Running locally

`robot`, `rebot`, `uv` and the doc-sync checker all run from `tools/qs-tester/`, so
suite paths are relative to it (`../../state/tests/quickstart.robot`).

### One-time setup

```bash
export DIAGRID_API_KEY=...     # a Diagrid API key
(cd tools/qs-tester && uv sync)
```

You'll also need the `diagrid` CLI on your `PATH` to create/delete a project (see
below); CI installs a pinned version — see "CLI version" below if you want the same
one locally.

### Create a project and run a suite

Every suite needs a Diagrid project. `ci/setup-project.sh` creates a throwaway one
and prints its name:

```bash
export LANG_ID=python
eval "$(bash tools/qs-tester/ci/setup-project.sh | grep '^PROJECT=')"

cd tools/qs-tester
uv run robot --include python --variable PROJECT:$PROJECT \
  --outputdir results/state ../../state/tests/quickstart.robot
```

Delete it when you are done — these are not free:

```bash
bash tools/qs-tester/ci/teardown-project.sh "$PROJECT"
```

The only thing the harness ever rewrites in a documented command is the project
name. Every canonical quickstart README spells `--project <api>-quickstart` in
its `dev run`, and `Start Quickstart` substitutes the ephemeral name for it. All
five agent READMEs are the exception: their `dev run` is bare, because a
documented `project create ... --use` already selected the project, and the
suites reproduce that bareness on purpose — see "The `dev run` command can be
bare" below. For those, the substitution lands in the documented `project
create` (and `project delete`, where the README documents one — neither
`agents/langgraph`, `agents/langgraph/enterprise-identity` nor
`agents/langchaingo/enterprise-identity` does) commands
instead. Everything else — the file, the
flags, `mvn spring-boot:run`, the `uv run` prefix — runs exactly as the README
shows it.

### Selecting languages and APIs

Each canonical suite has four tests tagged by language; each agent-family suite
has one (`agents/langgraph` and `agents/microsoft-dotnet` have a second, tagged
`crash-recovery`), each tagged with its language, its own name and `agents`. Filter with
`--include` / `--exclude` (repeatable, `--include` ORs):

```bash
# one language, one API
uv run robot --include python --variable PROJECT:$PROJECT \
  ../../state/tests/quickstart.robot

# two languages
uv run robot --include csharp --include java --variable PROJECT:$PROJECT \
  ../../pubsub/tests/quickstart.robot

# all four APIs, one language, one combined report
uv run robot --include python --variable PROJECT:$PROJECT --name "Quickstarts (python)" \
  ../../workflow/tests/quickstart.robot ../../state/tests/quickstart.robot \
  ../../pubsub/tests/quickstart.robot ../../invocation/tests/quickstart.robot
```

Only one language at a time per project: all four languages of a given quickstart
share appIDs (`order-app`, `publisher`/`subscriber`, `client`/`server`,
`durable-workflow`) and ports 5001/5002, so two languages cannot run concurrently in
one project or on one machine.

### Two kinds of quickstart

The canonical APIs (`workflow`, `state`, `pubsub`, `invocation`) are an
(api × language) matrix: one suite per API, four language-tagged tests, all data
in `variables/quickstarts.py`.

Agent-family quickstarts (`agents/*`, `dapr-agents/*`, `mcp-auth/*`) are not a
matrix. Each has exactly one language, its own suite beside it at
`<quickstart-dir>/tests/quickstart.robot`, and its own data module. They are not
a flat two-level list either: `agents/spring-ai/event-planner` sits three
segments deep, so nothing here may assume a `<family>/<name>` shape. Six things
differ and are worth knowing before you touch one:

1. **They provision themselves.** Most of their READMEs document `diagrid
   project create` with per-quickstart managed-service flags, then `agent
   create`, and sometimes `app create` and `apply -f`, so the suite runs those
   documented commands through `Run Documented Commands`. The flags are transcribed data,
   not a constant: `agents/langgraph` and `agents/microsoft-dotnet` both
   document `--deploy-managed-kv --deploy-managed-pubsub --wait --use`, while `agents/spring-ai/event-planner`
   documents the same set without `--deploy-managed-pubsub`. (The older
   `--enable-agent-infrastructure` was replaced by these flags and appears in no
   README any more — a document that still states it as current is stale.)
   Not every one of them provisions, though: `agents/dapr-agents/orchestrator`
   documents no `project create` at all, and `mcp-auth/python` documents one
   with no managed-service flags — read the README you are testing rather than
   the family (the skill's `references/agent-quickstart.md` catalogues the
   three shapes). `ci/setup-project.sh` is for the canonical suites, whose
   READMEs document no provisioning at all, and for an agent quickstart whose
   README documents none either.
2. **The `dev run` command can be bare.** All twelve non-`enterprise-identity` agent suites here follow a
   documented `project create ... --use` with a `dev run` carrying no
   `--project`. The suite reproduces that exactly, so a regression in `--use`
   fails here. (`mcp-auth/python` documents the opposite — an explicit
   `--project` — which is why this is per-quickstart data too.)
3. **Assertions are structural.** Responses contain model output, so the suites
   assert a status code, a named field being present and non-empty where a
   response shape is known, and a log marker showing the expected tool ran. Be
   careful with the status code: **none of the four READMEs behind the
   `status: 200` suites documents one** (`agents/langgraph`,
   `agents/microsoft-dotnet`, `agents/spring-ai/crash-recovery`,
   `agents/spring-ai/event-planner`), so that 200 is an assumption rather than a
   transcription, and for some of them it is probably wrong — see "Limitations".
   The two `enterprise-identity` suites are the counterexample: each README prints
   `HTTP/1.1 401 Unauthorized`, so their `status: 401` really is transcribed, and
   the response carries no model output, which is why they can assert an exact
   `body` as well.
4. **The manifest row's `name` is a path, and it has a 26-character budget.** An
   agent row's `name` is the quickstart's path below `agents/` with slashes
   replaced by dashes (`agents/spring-ai/event-planner` →
   `spring-ai-event-planner`), which makes it unique by construction. It is also
   the leg CI hands `ci/project-name.sh`, so the ephemeral project is
   `qs-ci-agents-<name>-<run-id>`. Diagrid caps that at 55 characters, and the
   binding run id is the *local* fallback (`local` plus a 10-digit epoch, 15
   characters — longer than a GitHub run id), which leaves exactly 26 for
   `name`. `suites.validate()` enforces it, so `ci/list-suites.py --validate`
   fails the lint job in seconds instead of failing at `diagrid project create`
   inside a nightly leg and leaking a half-made project. A row that needs more
   room may carry an explicit, shorter `leg`, which `suites.leg_id` prefers over
   `name`; `spring-ai-event-planner` at 23 characters is the tightest real case
   so far and needs no such escape hatch.
5. **`connected_apps` is part of every agent data module.** Its
   `get_quickstart()` returns `connected_apps`, the `(appID, appPort)` pairs
   read out of the quickstart's dev config. `Start Quickstart` records those app
   IDs into `@{CONNECTED_APP_IDS}` so `Stop Quickstart` can call `Release App
   Connection` for each, which is what keeps a finished run from leaving a
   `trust.diagrid.io` endpoint pointing at a dead tunnel; `Wait Until Apps
   Connected` waits for the matching `Connected App ID "<id>" to
   http://localhost:<port>` line. That an agent app emits that line at all was
   **confirmed** by the 2026-08-27 live run, so the appPort rule ("Readiness
   markers are not uniform per API" below) holds here too.
6. **They need a Diagrid-attach gate that the canonical suites do not.** Every
   readiness signal above — the connection line, the readiness marker, the
   health probe — is satisfied by the *local* process. None of them means
   Diagrid has attached to the app, and a workflow call made before it has does
   not fail: it hangs, and it never recovers. Measured on `agents/langgraph`,
   2026-08-27: the documented POST fired 25 ms after the health probe went green
   hung for the full 120 s client timeout and never created a workflow instance,
   and **twelve retries over 181 s never got it back** — the first call into the
   window poisons the app's workflow client for good. That is why the gate runs
   *before* the first request instead of wrapping it in a retry. Gated on
   `${qs}[catalyst_probe_markers]`, the same request answered 200 in ~1 s on
   three consecutive runs. The marker is an *inbound* request from Diagrid in
   the app's own captured output (`GET /dapr/config` for langgraph), so it is
   per-quickstart data like `READY_MARKERS`. Only `agents/langgraph` has a
   verified marker; the other two carry `CATALYST_PROBE_MARKERS = ()` and a note.
   Two active probes were tried first and are **vacuous** — see "The
   Diagrid-attach gate" in the skill's `references/agent-quickstart.md`.

Nightly membership is per suite (`nightly` in the manifest), and CI reads it
only for agent-family rows — the nightly runs every canonical language and
API. Each agent leg costs a project with managed services plus real model
tokens, so suites left at `nightly: False` run only on `workflow_dispatch` and
on pull requests that change them.

A plain `workflow_dispatch` runs the canonical matrix and **every** registered
agent suite, which is a project per language plus a project per suite, in the
`shared-production` environment, and any failure files the `e2e-failure` issue.
To check only some suites, give the `suites` input comma-separated suite names
(the `name` column of `suites.py`, no spaces). That skips the canonical matrix and
runs just those agent suites. An unknown name fails the `plan` job before
anything is provisioned.

```bash
gh workflow run e2e-quickstarts.yml --ref <branch> -f suites=crewai,adk
```

### Which legs a pull request runs

Every pull request runs the workflow. The `plan` job lists the changed paths
and `ci/select_suites.py` maps each one onto legs, reading only `suites.py`:

| Changed path | Legs |
|---|---|
| `state/python/...` | `e2e / python`, running `state` only |
| `state/tests/quickstart.robot` | `state` in all four languages |
| `agents/crewai/...` | `e2e / agents-crewai` |
| `agents/langgraph/enterprise-identity/...` | `e2e / agents-enterprise-identity` only (deepest quickstart wins) |
| `tools/qs-tester/variables/agents_<x>.py` | that agent suite |
| `tools/qs-tester/variables/quickstarts.py` | every canonical leg |
| the rest of `tools/qs-tester/`, the workflow, `.github/diagrid-cli-version` | the wide set: every canonical leg and the nightly agent suites |
| any `*.md`, any Dockerfile | nothing |
| `tools/qs-tester/{docsync,tests,resources/tests}/` | nothing (the `lint` job covers them) |
| anything else, e.g. `dapr-agents/`, `agents/base` | nothing (no suite reads it) |

READMEs select nothing because suites run the commands transcribed into
`variables/`, not the README; doc-sync in `lint` fails a README whose commands
no longer match. A suite at `nightly: False` is not in the wide set but does run
when its own files change.

Nothing selected means nothing is provisioned, and `e2e-summary` still passes,
so it can be the required check. It fails if any leg or `lint` fails, and when a
selected leg cannot get the secrets it needs. A pull request from a fork gets
no secrets: its legs are skipped with a warning. A Dependabot pull request gets
only Dependabot secrets, so `DIAGRID_API_KEY` (and `OPENAI_API_KEY` or
`ANTHROPIC_API_KEY` for agent suites that call a model) must exist as
Dependabot secrets for its legs to run.

Legs from every run share `E2E_PROJECT_SLOTS` (2) project slots through
`ci/wait-for-slot.sh`. A leg waits rather than being cancelled, so no run
cancels another and no project leaks.

### Running an agent-family suite locally

Every suite's log-marker and readiness waits read from three variables defined
in `resources/process.resource`: `${MARKER_TIMEOUT}` (default `60s`),
`${READINESS_TIMEOUT}` (default `180s`) and `${CONNECT_TIMEOUT}` (default
`180s`). All are overridable with `robot --variable`, which is what lets the
mutation check below give up in seconds instead of waiting out a three-minute
readiness timeout.

**Do not shorten `${CONNECT_TIMEOUT}`.** It bounds `Wait Until Apps Connected`
alone, which waits on Diagrid establishing the dev tunnel — measured at 32-36s
against a real project, where every other wait finishes in about five seconds.
It is a separate variable precisely so the mutation check can shorten the others
without starving it. When the two were one variable, the documented
`--variable READINESS_TIMEOUT:20s` killed the connection gate at 20s and the run
died before reaching the mutation; `check_mutation.py` rejected the result (the
target keyword came back `NOT RUN`), but only after a Diagrid project had been
spent on a run that proved nothing.

```bash
export DIAGRID_API_KEY=...
export OPENAI_API_KEY=...           # whichever secrets the manifest row lists
eval "$(bash tools/qs-tester/ci/project-name.sh agents-langgraph | grep '^PROJECT=')"
bash tools/qs-tester/ci/login.sh
cd tools/qs-tester
uv run robot --variable PROJECT:$PROJECT --outputdir results/agents-langgraph \
  ../../agents/langgraph/tests/quickstart.robot
bash ci/teardown-project.sh "$PROJECT"
```

`agents/langgraph/README.md` documents no cleanup step, so `TEARDOWN` in its data
module is empty and `ci/teardown-project.sh` is what actually deletes the
project here — not a safety net finding nothing already gone, which is what it
would be for an agent quickstart whose README documents its own
`diagrid project delete` (`agents/microsoft-dotnet` does). It stays in the
sequence either way, because for a quickstart that does self-delete it is the
net for a suite that died before reaching its own teardown.

To prove an assertion is not vacuous, re-run with the assertion broken and
require a failure. Two things make this check mean something.

**A second, empty project.** Not the one the green run just used. An
agent-family suite provisions itself inside `SETUP` from its README's documented
`project create` and `agent create`, and `Run Documented Commands` stops at the
first non-zero exit — so against the first project the `project create` fails,
the suite dies in `SETUP`, and the mutated assertion is never reached. That run
exits non-zero without proving anything.

**A verdict on which keyword failed**, not on robot's exit code. Any failure
makes robot exit non-zero; only a FAIL on the mutated assertion is evidence.
`ci/check_mutation.py` reads the mutated run's `output.xml`, requires a keyword
with the given name to have status FAIL, and (given a third argument) requires
the mutation's sentinel to appear in its failure message. A keyword the run never
reached is recorded `NOT RUN` and fails this check.

The override goes through a generated variable file rather than `--variable`,
because `--variable` can only set scalars and the interesting targets
(`READY_MARKERS`, `REQUESTS`) are tuples:

```bash
eval "$(bash ci/project-name.sh agents-langgraph-mut | grep '^PROJECT=')"
MUT_PROJECT="$PROJECT"

mkdir -p results/mutated
cat > results/mutated/mutate.py <<'EOF'
READY_MARKERS = ("__mutation_check__",)
EOF
uv run robot --variable PROJECT:$MUT_PROJECT \
  --variablefile results/mutated/mutate.py \
  --variable READINESS_TIMEOUT:20s --variable MARKER_TIMEOUT:20s \
  --outputdir results/mutated ../../agents/langgraph/tests/quickstart.robot

# The verdict. Exits non-zero unless the mutated assertion is what failed.
uv run python ci/check_mutation.py results/mutated/output.xml \
  "Wait Until Ready Marker" "__mutation_check__"

bash ci/teardown-project.sh "$MUT_PROJECT"
```

A PASS from the mutated robot run means the assertion never fails and is
worthless. A non-zero exit that `check_mutation.py` rejects means the run broke
somewhere else and the assertion is still unproven.

`.claude/skills/add-quickstart-e2e-test/scripts/verify-live.sh` runs this whole
sequence — green run, mutated run against a second project, verdict, teardown of
both on every exit path including SIGINT — for agent-family suites. It refuses
canonical suites, which need `ci/setup-project.sh` and one language at a time
(see "Create a project and run a suite" above); for those, run the two robot
invocations by hand with `--include <language>` and finish with the same
`check_mutation.py` call, naming the keyword your mutation targets
(`POST And Expect`, say, if you broke `STATE_STORE_BODY`).

**The crash-recovery suites have their own mutation, and a script for it.** Their
claim is that the restarted app does not re-run step 1, which is the assertion
`Log Should Not Contain ${log_again} ${STEP1_MARKER}`, and that fails at the *end* of
the suite, so the readiness-gate mutation above would prove nothing about it.
`ci/verify-replay-mutation.sh` swaps `STEP1_MARKER` for a string that does appear in
the recovery log (a prefix of step 2's start line, shared by its armed and un-armed
variants, and present in the crash log too so the pre-crash wait still passes) and
requires `Log Should Not Contain` to fail naming it. It runs
`verify-live.sh` underneath, with `MUTATED_RUN_ARGS` emptied so the post-restart waits
keep their own timeouts.

```bash
# Premises only: no keys, no Diagrid. Run this first.
bash tools/qs-tester/ci/verify-replay-mutation.sh --dry-run \
  crewai adk openai-agents pydantic-ai strands deepagents mastra

# The real thing: two full runs per suite (about 5 minutes) and model tokens for both.
export DIAGRID_API_KEY=... OPENAI_API_KEY=...
bash tools/qs-tester/ci/verify-replay-mutation.sh crewai
```

It covers the seven crash suites that call OpenAI. `claude-agents` needs
`ANTHROPIC_API_KEY`, and `langgraph` and `microsoft-dotnet` use a canned model, so
pass those to `verify-live.sh` directly with the same mutation if you want them covered.

### Checks that need no Diagrid project

```bash
cd tools/qs-tester

# resolve syntax, keywords and variables without running anything — every suite
# in the manifest, canonical and agent-family alike
uv run robot --dryrun --variable PROJECT:dryrun --outputdir results/dryrun \
  $(uv run python ci/list-suites.py --paths)

# assert every registered suite's manifest row is well-formed
uv run python ci/list-suites.py --validate

# assert the READMEs and the harness still agree, canonical and agent-family alike
uv run python docsync/check_readme_sync.py --all

# assert the add-quickstart-e2e-test skill's own `diagrid` examples are still
# commands some quickstart README documents
uv run python docsync/check_skill_docs.py

# unit-test the doc-sync checkers and the manifest itself
uv run pytest -q

# the harness's own keyword tests, no Diagrid project or credentials needed
uv run robot resources/tests
```

`ci/list-suites.py --paths` reads `variables/suites.py`, so this is the same
command the CI `lint` job runs, and registering a new suite there is what puts it
under this check — no separate edit here. Filtering to only the four canonical
suites, for a quicker local loop, means falling back to the glob
(`../../*/tests/quickstart.robot`): the single `*` matches one path segment, so
it resolves to exactly `workflow`, `state`, `pubsub`, `invocation` and does not
reach agent-family suites, which live at least two segments deep
(`agents/langgraph/tests/quickstart.robot`, and three for
`agents/spring-ai/event-planner/tests/quickstart.robot`).

### CLI version

The `diagrid` CLI installer (`https://downloads.diagrid.io/cli/install.sh`) does
**not** take the version as a positional argument. It reads the `RELEASE_VERSION`
environment variable and requires the leading `v` (its GCS layout depends on it):

```bash
curl -sL https://downloads.diagrid.io/cli/install.sh | RELEASE_VERSION="v1.152.0" bash
```

CI installs the version pinned in `.github/diagrid-cli-version`; use the same
value locally if you want CI parity. The `Diagrid CLI bump` workflow opens a PR
when a newer CLI is released.

## When a suite fails

Open `results/<api>/log.html` — it shows every keyword with its arguments and the
captured HTTP response. The `diagrid dev run` output is captured to
`results/<api>/<api>-dev-run.log`; log-marker failures are usually clearest there.

Two failure shapes worth recognising:

- **A response body mismatch** is either a transcription error in
  `variables/quickstarts.py` or genuine drift between a README and its app. Check
  the README before changing the table.
- **A log marker timing out** usually means the wording changed in the app. The
  marker table records which markers are language-invariant and which are not;
  see the per-marker comments in the "Log markers" section of
  `variables/quickstarts.py` for why each is truncated where it is.
- **A 500 on the invocation request** means Diagrid could not reach the server app
  through the dev tunnel. Curl the API directly to see the error the client app
  discards (`client/main.py` logs only `result.reason`):

  ```bash
  TOKEN=$(diagrid appid get client --project "$PROJECT" -o json | jq -r .status.apiToken)
  URL=$(diagrid project get "$PROJECT" -o json | jq -r .status.endpoints.http.url)
  curl -i -X POST "$URL/neworder" -H 'dapr-app-id: server' -H "dapr-api-token: $TOKEN" \
    -H 'content-type: application/json' -d '{"orderId":1}'
  ```

  `ERR_DIRECT_INVOKE ... app is not in a healthy state` means the app channel is
  not routable: either the startup window the gate exists to absorb, or a project
  whose app connection was never released (see `Release App Connection`).

### Readiness markers are not uniform per API

`diagrid dev run` only prints `Connected App ID "<id>" to http://localhost:<port>` for
an app that has a **non-zero `appPort`** in its dev config. This is not the same for
every language of a given API: pubsub's `publisher` has an `appPort` in csharp and
python but not in java or javascript, so `diagrid dev run` emits that connection
line for the publisher in only two of the four languages (java and javascript wait
on the subscriber's line only). `CONNECTED_APPS` in `variables/quickstarts.py` is
therefore keyed by `(api, language)`, not by API alone — do not "simplify" it back
to a per-API dict, the divergence is real and verified against each language's dev
config, not a typo.

## Adding a language or API

1. Add its entries to every dict in `variables/quickstarts.py`, transcribed from the
   new README.
2. Add a tagged test case to the relevant suite calling the existing keyword.
3. Run `uv run python docsync/check_readme_sync.py --all` — it will tell you what you
   missed.
4. Add the language to the CI matrix in `.github/workflows/e2e-quickstarts.yml`, and a
   runtime-setup step for it.

## Limitations

- **Only the invocation suite has been run against a real Diagrid project**, and
  only its `python` and `csharp` legs (2026-08-24). python failed first — the client
  returned 500 because Diagrid could not yet route to the server app — which is
  what `Wait Until Not Server Error` was added for; it then passed, and a repeat run
  logged the gate absorbing two real 500s over 6.5s before the documented 200. The
  race is not python-specific: a hand-run csharp session answered 500 on the first
  POST after both readiness signals were satisfied too. Both legs pass with the
  gate. The teardown fix was verified the same way: the `server` app ID's app
  endpoint is cleared after the suite, where it used to keep a dead
  `trust.diagrid.io` tunnel.
  The other three canonical suites have been verified only with `robot --dryrun` (syntax,
  keywords, variables resolve) and the doc-sync checker (the READMEs and the harness
  agree on what commands exist), so their assertions have not been seen to pass —
  or to fail correctly — against the real thing.
- java and javascript were checked by reading their clients, not by running them:
  both return 500 for a failed invocation (`ResponseEntity.status(500)`,
  `res.status(500)`), which is the signal the gate polls, so the gate is sound for
  all four. The way to confirm a client's failure mapping without waiting for the
  race is to disconnect the target app mid-session
  (`diagrid dev stop --id server`) and POST to the client: that is how csharp's
  mapping was verified. Note that `dev stop` also kills the local `diagrid dev run`
  process, which is harmless in teardown (the process tree is already stopped by
  then) but will end a session you are still using.
- **Nine agent rows are `nightly: True`: `agents/langgraph`, the seven OpenAI crash suites (`crewai`,
  `deepagents`, `adk`, `openai-agents`, `pydantic-ai`, `strands`, `mastra`) and `agents/claude-agents`;
  every other agent row is `nightly: False`.** The bar for that flag is a green live run *plus* a mutation
  check the verdict tool accepts. langgraph cleared both on 2026-08-28; the seven
  crash suites cleared both on 2026-10-17, where the mutation check
  (`ci/verify-replay-mutation.sh`) proves one assertion each, that step 1 is not
  re-run after the restart. `agents/claude-agents` is `True` on a green live run alone, with
  no mutation check yet: `verify-replay-mutation.sh` does not cover it, so run
  `verify-live.sh` directly. Where the others stand:
  - `agents/microsoft-dotnet` has the first half. Its first green live run was
    2026-09-02, with no model key, after the readiness fix recorded in its
    `suites.py` row. No mutation check, so it stays `False`.
  - `agents/spring-ai/crash-recovery` has the first half. Green live run
    2026-09-02, offline, covering the crash and the recovery. No mutation check.
  - `agents/spring-ai/event-planner` **cannot reach the first half**, and no
    amount of suite work changes that; see its own bullet below.
    - The `enterprise-identity` suites have **neither** half: no live run in the
      scheduled build and no mutation check. Each does have an offline measurement
      that its one HTTP assertion is real — the app builds, serves on its
      documented port, and answers both documented routes 401
      `{"error":"oauth.missing_token"}`. See their own bullet below.
  The bullets that follow are what the missing halves cost.
- **`agents/langgraph` has run against real Diagrid three times and not yet
  passed**, but each run has failed further along than the last. 2026-08-27:
  - Runs 1 and 2 died 120s into the documented POST, which hung and never created
    a workflow instance — the suite was firing inside Diagrid's attach window
    (the sixth bullet of "Two kinds of quickstart"). Run 2 also proved the *first*
    gate written for this, an active probe of the app's own
    `GET /agent/run/{workflow_id}`, was **vacuous**: it passed in 76ms and the
    POST hung anyway. It was removed, not patched.
  - Run 3, with `Wait Until Catalyst Attached` in place, got past the window —
    the gate waited 6.0s and the POST was answered in 5.4s. It then failed on
    `InvalidExpectedStatus: 200`: RequestsLibrary rejects a non-string
    `expected_status`, and an agent suite reads its status from a Python data
    module, where `200` is an int. Latent in all three agent modules from the
    start and invisible until now, because the hang always raised first. Fixed by
    converting in `POST And Expect`/`GET And Expect`/`POST And Expect Field`, with
    the int path now covered in `resources/tests/keywords.robot` — every test
    there had been passing a Robot literal, which is already a string, which is
    exactly why the harness's own tests could not catch it.
  Between them these runs settled a lot that was previously only reasoned:
  `SETUP`'s documented `project create` and `agent create` both succeed (7-11s
  together); `diagrid dev run` does print `Connected App ID "schedule-planner" to
  http://localhost:8005` for an agent app, so `CONNECTED_APPS` is right and
  `Wait Until Apps Connected` is not vacuous (32-36s); the `Uvicorn running on`
  marker arrives; `HEALTH_PROBES`' `GET /dapr/subscribe` really answers 200
  against the live app; and teardown releases the app connection.
  The gate was additionally verified out-of-suite against a real project with an
  OpenAI-free clone of `main.py`, so the LLM could not be the variable: 4/4
  ungated runs hung permanently at readiness+0, 3/3 gated runs answered 200 in
  ~1s, marker arriving at t+1s, t+3s and t+3s.
  - A hand-run of the same quickstart on 2026-08-28 then completed the whole
    documented flow (LLM call, `tools` node, `COMPLETED`) and showed the suite's
    remaining assertion could never have passed: `REQUESTS[0]["log_marker"]` was
    `check_availability`, and **nothing prints that string** — `call_tools` in
    `main.py` invokes the tool without logging it. doc-sync did not catch it
    because it only requires a marker to appear *somewhere* in the README, and
    the prose "Use the `check_availability` tool" satisfied that. The marker is
    now `[ACTIVITY] Executing node 'tools' as Dapr activity`, which the SDK really
    prints and which the README now documents in a `text` block, and
    `REQUESTS[0]["field"]` is `"status"` — a key the response envelope carries
    only on the completed path.
  - Run 4, with all of the above in place, **passed end to end** against a real
    Diagrid project (2026-08-28).
  - The mutation check then passed on 2026-08-28, but only on the second attempt,
    and the first attempt is the more useful record. It failed with
    `Wait Until Apps Connected` timing out at 20.07s, because the documented
    recipe's `--variable READINESS_TIMEOUT:20s` starved a gate that legitimately
    takes 32-36s — so the run died before reaching the mutation.
    `ci/check_mutation.py` rejected it (`statuses seen: NOT RUN`), which is
    exactly what that tool exists for: robot exited non-zero both times, and only
    one of the two runs proved anything. `${CONNECT_TIMEOUT}` now bounds the
    connection gate separately. On the retry the gate took its honest 36.10s and
    the mutated `Wait Until Ready Marker` failed at 20.08s naming the sentinel.
  Still open, and worth knowing before trusting the green:
  - The mutation targeted `READY_MARKERS` only. The two assertions added while
    getting this suite green — the `[ACTIVITY] Executing node 'tools'` log marker
    and `Wait Until Catalyst Attached` — have **not** been shown to fail when what
    they check breaks. Given this suite already shipped one gate that passed in
    76ms while doing nothing and one marker that could never match, those are the
    two least worth taking on trust.
  - The doc-sync gap that let `check_availability` through is now closed: a log
    marker must appear inside a fenced block, so a prose mention no longer counts
    as documentation that the app prints it. `READY_MARKERS` is exempt on
    purpose — `Uvicorn running on` is documented as inline code in a sentence.
- **`agents/microsoft-dotnet` and `agents/spring-ai/event-planner` have both now
  run live** (2026-09-02), which settled the two weaknesses below in opposite
  directions. Neither run needed a model key: both quickstarts ship a canned
  offline model, `event-planner`'s added in the same change as this note.
  - **`HEALTH_PROBES` is empty for both, on purpose.** Neither app serves a GET
    route — `microsoft-dotnet`'s `Program.cs` registers only
    `app.MapPost("/run")`, and `event-planner`'s `EventPlannerController` only
    `@PostMapping("/run")`, with no `spring-boot-starter-actuator` on the
    classpath — so `Wait Until Apps Healthy` does nothing for them and readiness
    rests on the connection gate. `agents/microsoft-dotnet` still has its
    documented `Established gRPC bidirectional stream with Dapr sidecar` marker;
    `agents/spring-ai/event-planner`'s README documents no readiness wording at
    all, so `READY_MARKERS` is empty too and the connection line is the *only*
    readiness signal that suite has.
  - **Both assert `status: 200` on the trigger request, and the live runs split
    on it.** The worry was that neither app would answer the call at all, tool 2
    crashing the process mid-request by design.
    - `agents/microsoft-dotnet` **does** answer 200. Its README's "The process
      exits — this is expected" describes a later documented step, not the
      trigger, so the assertion was right and the suite is green.
    - `agents/spring-ai/event-planner` **never can**.
      `EventPlannerTools.stepTwoCompare` calls `Runtime.getRuntime().halt(1)`
      *unconditionally* — no flag, no property, no env var — so the JVM dies
      before the controller returns. The 200 is unreachable by design rather
      than by accident, and the README's documented outcome is the **recovery**,
      reached only by commenting that line out and restarting — a source edit no
      suite should make. So the assertion stays as it is and the suite stays red
      and `nightly: False`, which is the honest state rather than a gap to be
      closed: the fix belongs in the quickstart (make the crash a runtime
      request, as `crash-recovery`'s `kill_after_seconds` does) not in the
      harness. Encoding "the connection dies" as the expectation would assert the
      crash as the documented outcome and quietly retire the recovery from
      coverage.

      **It took two runs to see that, and the first one lied.** Run 1 failed with
      `Connection refused` having logged no Spring Boot output at all: this suite
      had no readiness gate but `Wait Until Apps Connected`, which the CLI prints
      while Tomcat is still starting, so the POST raced the listener and the run
      never reached the quickstart. That is the same vacuous-gate failure the
      `check_availability` marker and the 76ms langgraph probe already taught, on
      its third suite. Gated on `SERVING_MARKER` (`Tomcat started on port 8080`,
      read from the app's own output) run 2 got the real answer: TOOL 1 and TOOL 2
      both fire and the client sees `RemoteDisconnected`. A red suite is only
      worth keeping if it is red for the documented reason — otherwise it is a
      race dressed up as a finding.
- **The five `enterprise-identity` suites cover the inbound-identity plumbing and
  the rejection path only.** Each asserts its two documented requests — the
  unauthenticated `GET /whoami` and `POST /agent/run` — at 401 with the exact
  body `{"error": "oauth.missing_token"}`. That much was measured offline before
  registration, with no Diagrid and no network, along with the malformed-token
  outcome none of them asserts: **401 `oauth.decode_error`** for go and
  typescript, and a **500** for python.
  - **The authenticated calls are unreachable from this harness.** Both documented
    `diagrid call invoke` forms are in `UNCOVERED`: no keyword here takes headers,
    and this harness cannot mint a credential. So nothing in these suites proves a
    verified identity reaches the app's handler. Each README documents the 200 and
    the 403 too, and reaches them through an opt-in offline issuer, which is the
    basis for the test beside each quickstart rather than for these suites: it
    replaces Diagrid entirely and binds the same port as `dev run`. Those tests
    prove nothing about Diagrid, and these suites prove nothing about a
    credential, so neither stands in for the other.
  - **The reason none of them should be read as identity coverage: the 401 is
    returned *before* the verifier is built.** An unauthenticated request answers
    `401 oauth.missing_token` even with no issuer discoverable, so the assertions
    pass unchanged against a project on which inbound identity was never enabled,
    while every credential-bearing request to that same app would answer 503.
    These suites cannot distinguish those two projects.
  - `HEALTH_PROBES` and `CATALYST_PROBE_MARKERS` are both `()`. Authentication is
    required on every route, so no path can produce the 200 `Wait Until Apps
    Healthy` polls for — which is also why each quickstart exposes no health route
    and its dev config sets `enableAppHealthCheck: false`. And none of them starts
    a workflow, so they never enter the attach window that gate exists for.
    Readiness rests on the connection gate plus one listening marker.
  - **Their `status: 401` is a transcription**: each README prints
    `HTTP/1.1 401 Unauthorized` and the body beneath the documented curl.
  - Registering these added two runtimes to this family: `go`, which needed a
    `Set up Go` step in the `e2e-agents` job, and `javascript`, whose `setup-node`
    step had never run for an agent suite before.
  - **None of the four agent READMEs behind a `status: 200` documents a status
    code**, so `REQUESTS[...]["status"] = 200` in `variables/agents_langgraph.py`,
    `variables/agents_microsoft_dotnet.py`,
    `variables/agents_spring_ai_crash_recovery.py` and
  `variables/agents_spring_ai_event_planner.py` is an assumption in every case,
  not something transcribed. (`variables/agents_enterprise_identity.py` is the
  exception — see the bullet above.) For `agents/langgraph` a 200 is at least plausible
  — the endpoint returns normally — but it is still unverified. For the other
  two it is worse than unverified; see the bullet above.
  `agents/microsoft-dotnet/enterprise-identity` is the exception: its README
  prints `HTTP/1.1 401 Unauthorized` and the body beneath the documented `curl`,
  so both statuses in `variables/agents_enterprise_identity_csharp.py` are
  transcribed rather than assumed — and both were measured offline against the
  shipped middleware. If that README ever stops showing the status, they become
  assumptions and the data module's comment has to say so.
- **The connection line for an agent app is now observed, not inferred.** It
  began as an inference in every agent data module — read from the quickstart's
  dev config via the appPort rule ("Readiness markers are not uniform per API"
  above) — and `diagrid dev run` has since been seen to print it for the other
  four:
  `agents/langgraph` (2026-08-27), then `agents/microsoft-dotnet`,
  `agents/spring-ai/crash-recovery` and `agents/spring-ai/event-planner`
  (2026-09-02). That closes the risk this bullet used to carry for
  `agents/spring-ai/event-planner`, whose entire readiness gate it is.
- **Three `agents/*` quickstarts have no suite at all**
  (`agents/dapr-agents/durable-agent`, `agents/dapr-agents/orchestrator`,
  `agents/spring-ai/durable-memory`), and neither do the top-level `dapr-agents/*` or `mcp-auth/*`. Nothing detects drift in them beyond
  `docsync/check_skill_docs.py`, which only sees the commands the skill itself
  quotes. Adding a suite is what the `add-quickstart-e2e-test` skill is for.
- **The CI workflow itself has never been executed.** Everything wired for
  agent-family suites is static analysis (YAML parse, `actionlint`, the
  credential-free harness commands above). Someone has to push the branch and
  run one `workflow_dispatch` before the nightly schedule can be trusted.
- Three things in particular remain unproven for the canonical suites and matter most:
  1. That the log-marker assertions (readiness markers, "log marker timing out"
     above) genuinely **fail** when the marker they wait for is absent from the
     `diagrid dev run` output, rather than passing vacuously.
  2. That the pubsub subscriber-delivery assertion genuinely **fails** when the
     subscription is broken. This is the single most important unproven assertion
     in the harness: if it does not actually fail on a broken subscription, a
     broken subscription ships green.
  3. The real `GET /workflow/status/{id}` response shape for csharp, java, and
     javascript. No README documents it — only the python README shows a status
     body (`"runtimeStatus":1`) — which is why those three languages' status
     assertions are deliberately weak (HTTP 200 plus non-empty body only, no
     shape check).
- doc-sync is a string presence and equality check, not a proof of execution. It
  catches a README edit the suites have not followed; it does not guarantee every
  documented command is executed and asserted. One exception, added after it let a
  broken marker through: a `log_marker` must be found inside a fenced block, not
  merely somewhere in the file.
- The suites test only the documented flow. `DELETE /order/{id}` and
  `POST /workflow/terminate/{id}` exist in every implementation but are documented
  in no README, so they are untested. Documenting them brings them under test.
- **Model nondeterminism.** Agent-family suites assert structure, not content: a
  status code (assumed, not documented — see the bullets above), a non-empty
  named field where a shape is known, and a tool-call log marker. A model
  refusal, a rate limit or an unusually slow completion can fail a leg without
  anything being wrong in the quickstart.
  There is no retry; if this proves noisy, one retry on the trigger request is
  the first thing to try.
- **One mutation check per suite** proves one assertion. The others are unproven
  in the same sense as the log markers above.
- **The mutation procedure itself has never been executed end to end.**
  `ci/check_mutation.py`'s verdict is unit-tested and was checked against two
  real `output.xml` files, and `verify-live.sh` parses correctly and refuses
  canonical suites (both checked), but neither script has run against Diagrid,
  so "the mutated run reaches its assertion because it gets its own project" is
  reasoning about `Run Documented Commands`, not an observation.
