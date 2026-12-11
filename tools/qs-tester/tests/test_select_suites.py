"""Which end-to-end legs a pull request runs, from the paths it changes.

These run against the real manifest, so a renamed quickstart or a dropped row
shows up here as well as in `--validate`.
"""

import json
import subprocess
import sys
from pathlib import Path

import select_suites
import suites

HARNESS = Path(__file__).resolve().parents[1]

ALL_APIS = "workflow state pubsub invocation"
NIGHTLY_AGENTS = {row["name"] for row in suites.agent_suites(nightly_only=True)}


def pick(*paths):
    selection = select_suites.select(paths)
    return selection.canonical_matrix(), {row["name"] for row in selection.agent_rows()}


def test_a_canonical_source_file_selects_one_language_and_one_api():
    canonical, agents = pick("state/python/app.py")
    assert canonical == [{"lang": "python", "apis": "state"}]
    assert agents == set()


def test_a_nested_canonical_file_selects_its_language():
    canonical, _ = pick("pubsub/java/publisher/src/main/java/App.java")
    assert canonical == [{"lang": "java", "apis": "pubsub"}]


def test_two_apis_in_one_language_share_one_leg():
    canonical, _ = pick("state/python/app.py", "workflow/python/app.py")
    assert canonical == [{"lang": "python", "apis": "workflow state"}]


def test_a_canonical_suite_file_selects_its_api_in_every_language():
    canonical, _ = pick("invocation/tests/quickstart.robot")
    assert [leg["lang"] for leg in canonical] == ["java", "javascript", "csharp", "python"]
    assert {leg["apis"] for leg in canonical} == {"invocation"}


def test_an_agent_quickstart_file_selects_its_suite_only():
    canonical, agents = pick("agents/crewai/main.py")
    assert canonical == []
    assert agents == {"crewai"}


def test_a_nested_quickstart_selects_the_deepest_suite():
    # agents/langgraph/enterprise-identity sits inside agents/langgraph.
    _, agents = pick("agents/langgraph/enterprise-identity/main.py")
    assert agents == {"enterprise-identity"}
    _, agents = pick("agents/langgraph/main.py")
    assert agents == {"langgraph"}


def test_suites_left_out_of_the_nightly_still_run_when_their_files_change():
    for path, name in [
        ("agents/goose/src/main.rs", "goose"),
        ("agents/spring-ai/crash-recovery/pom.xml", "spring-ai-crash-recovery"),
        ("agents/spring-ai/event-planner/pom.xml", "spring-ai-event-planner"),
        ("agents/spring-ai/enterprise-identity/identity-agent/pom.xml",
         "spring-ai-enterprise-identity"),
        ("agents/microsoft-dotnet/enterprise-identity/agent/Program.cs",
         "enterprise-identity-csharp"),
        ("agents/langchaingo/enterprise-identity/main.go", "enterprise-identity-go"),
        ("agents/langgraphjs/enterprise-identity/main.ts", "enterprise-identity-js"),
    ]:
        _, agents = pick(path)
        assert agents == {name}, path


def test_a_readme_selects_nothing():
    # Suites run the commands in variables/<data>.py, not the README; the lint
    # job's doc-sync fails a README whose commands drifted from that data.
    for path in ["state/python/README.md", "agents/crewai/README.md", "README.md",
                 "agents/spring-ai/README.md", "tools/qs-tester/README.md"]:
        assert pick(path) == ([], set()), path


def test_a_dockerfile_selects_nothing():
    assert pick("workflow/csharp/Dockerfile") == ([], set())
    assert pick("agents/mastra/Dockerfile") == ([], set())


def test_a_data_module_selects_its_suite():
    assert pick("tools/qs-tester/variables/agents_crewai.py") == ([], {"crewai"})
    canonical, agents = pick("tools/qs-tester/variables/quickstarts.py")
    assert len(canonical) == 4 and {leg["apis"] for leg in canonical} == {ALL_APIS}
    assert agents == set()


def test_shared_harness_code_selects_the_wide_set():
    for path in ["tools/qs-tester/resources/catalyst.resource",
                 "tools/qs-tester/ci/setup-project.sh",
                 "tools/qs-tester/variables/suites.py",
                 "tools/qs-tester/uv.lock"]:
        canonical, agents = pick(path)
        assert len(canonical) == 4, path
        assert {leg["apis"] for leg in canonical} == {ALL_APIS}, path
        assert agents == NIGHTLY_AGENTS, path


def test_the_workflow_and_the_cli_pin_select_the_wide_set():
    for path in [".github/workflows/e2e-quickstarts.yml", ".github/diagrid-cli-version"]:
        canonical, agents = pick(path)
        assert len(canonical) == 4 and agents == NIGHTLY_AGENTS, path


def test_the_wide_set_leaves_out_suites_not_in_the_nightly():
    _, agents = pick(".github/workflows/e2e-quickstarts.yml")
    assert "goose" not in agents
    assert "langgraph" in agents


def test_lint_only_harness_files_select_nothing():
    for path in ["tools/qs-tester/docsync/check_readme_sync.py",
                 "tools/qs-tester/tests/test_suites.py",
                 "tools/qs-tester/resources/tests/smoke.robot"]:
        assert pick(path) == ([], set()), path


def test_unrelated_files_select_nothing():
    for path in [".github/workflows/state_python.yaml", ".github/dependabot.yml",
                 "dapr-agents/durable-agent/app.py", "agents/base/pyproject.toml",
                 "mcp-auth/server.py", ".claude/skills/add-quickstart-e2e-test/SKILL.md"]:
        assert pick(path) == ([], set()), path


def test_no_paths_select_nothing():
    assert pick() == ([], set())


def test_every_path_gets_a_reason():
    selection = select_suites.select(["state/python/app.py", "README.md"])
    assert [path for path, _ in selection.reasons] == ["state/python/app.py", "README.md"]


def test_select_cli_prints_the_matrices_and_the_secrets_they_need():
    result = subprocess.run(
        [sys.executable, "ci/list-suites.py", "--select", "-"],
        input="agents/claude-agents/main.py\nstate/javascript/index.js\n",
        cwd=HARNESS, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["canonical"] == [{"lang": "javascript", "apis": "state"}]
    assert [leg["name"] for leg in out["agents"]] == ["claude-agents"]
    assert out["secrets"] == ["ANTHROPIC_API_KEY", "DIAGRID_API_KEY"]


def test_select_cli_needs_no_secret_when_nothing_is_selected():
    result = subprocess.run(
        [sys.executable, "ci/list-suites.py", "--select", "-"],
        input="README.md\n", cwd=HARNESS, capture_output=True, text=True,
    )
    out = json.loads(result.stdout)
    assert out["canonical"] == [] and out["agents"] == [] and out["secrets"] == []


def test_canonical_matrix_cli_narrows_to_one_language_and_api():
    result = subprocess.run(
        [sys.executable, "ci/list-suites.py", "--matrix", "canonical",
         "--language", "csharp", "--api", "pubsub"],
        cwd=HARNESS, capture_output=True, text=True,
    )
    assert json.loads(result.stdout) == [{"lang": "csharp", "apis": "pubsub"}]
