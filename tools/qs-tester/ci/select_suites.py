"""Decide which end-to-end legs a pull request needs, from the files it changes.

`variables/suites.py` stays the only list of suites. This module adds the rules
that map a changed path onto rows of it, so a new suite is selected by its own
directory the moment its row exists, with no path list to edit in the workflow.

A leg is one Diagrid project. A canonical leg is one language with the APIs to
run in it (the `e2e` job runs every API of a language against one project). An
agent leg is one agent-family suite.

The rules, in the order they are tried for each changed path:

1. Files no suite reads select nothing: Markdown anywhere, and Dockerfiles and
   `.dockerignore`. Suites run the commands transcribed into
   `variables/<data>.py`, never the README itself, and the lint job's doc-sync
   already fails a README whose commands drifted from that data. No suite
   builds a container image.
2. Harness inputs that every leg depends on select the wide set (below): the
   workflow, `.github/diagrid-cli-version`, and `tools/qs-tester/**` apart from
   the exceptions in rule 3.
3. Inside `tools/qs-tester`:
   - `variables/quickstarts.py` selects every canonical leg;
   - `variables/<data>.py` selects the agent suite whose row names that data;
   - `docsync/`, `tests/` and `resources/tests/` select nothing, because the
     lint job runs them on every pull request and no live suite imports them.
4. A path inside an agent-family quickstart selects that suite. Directories
   nest (`agents/langgraph/enterprise-identity` sits inside `agents/langgraph`),
   so the deepest matching quickstart wins.
5. `<api>/<language>/...` selects that language with that API. Any other path
   under a canonical API directory (`<api>/tests/...` and the like) selects
   that API in every language.
6. Anything else selects nothing. That includes quickstarts with no registered
   suite, such as `dapr-agents/` or `agents/base`, which no suite reads.

The wide set is every canonical leg plus the nightly agent suites, which is
what the scheduled run executes. Suites at `nightly: False` are not in it:
they have not met the nightly bar, so a harness change should not be blocked by
them. They still run whenever a path of their own changes (rule 4 or 3).
"""

from __future__ import annotations

from pathlib import PurePosixPath

import suites

# The order of the canonical matrix. Each build-heavy language is next to a
# fast one so the two project slots stay busy.
CANONICAL_ORDER = ("java", "javascript", "csharp", "python")

WIDE_PATHS = (
    ".github/workflows/e2e-quickstarts.yml",
    ".github/diagrid-cli-version",
)
HARNESS = "tools/qs-tester/"
# Harness directories that only the lint job reads.
HARNESS_LINT_ONLY = (
    "tools/qs-tester/docsync/",
    "tools/qs-tester/tests/",
    "tools/qs-tester/resources/tests/",
)
HARNESS_VARIABLES = "tools/qs-tester/variables/"


def _inert(path: PurePosixPath) -> bool:
    name = path.name
    return (
        name.lower().endswith(".md")
        or name == "Dockerfile"
        or name.startswith("Dockerfile.")
        or name.endswith(".Dockerfile")
        or name == ".dockerignore"
    )


def _agent_dirs():
    """(quickstart directory with a trailing slash, row), deepest first."""
    rows = suites.agent_suites()
    dirs = [(str(PurePosixPath(row["suite"]).parent.parent) + "/", row) for row in rows]
    return sorted(dirs, key=lambda pair: len(pair[0]), reverse=True)


def _canonical_rows():
    return {row["api"]: row for row in suites.SUITES if row["family"] == "canonical"}


class Selection:
    """What a set of changed paths needs, and why."""

    def __init__(self):
        # language -> set of APIs
        self.canonical: dict[str, set[str]] = {}
        # agent suite names
        self.agents: set[str] = set()
        # (path, effect) in input order, for the job summary
        self.reasons: list[tuple[str, str]] = []

    def add_canonical(self, api, languages):
        for language in languages:
            self.canonical.setdefault(language, set()).add(api)

    def add_wide(self):
        for api, row in _canonical_rows().items():
            self.add_canonical(api, row["languages"])
        self.agents.update(row["name"] for row in suites.agent_suites(nightly_only=True))

    def canonical_matrix(self):
        """Matrix rows for the `e2e` job: one per language, APIs in manifest order."""
        api_order = [row["api"] for row in suites.SUITES if row["family"] == "canonical"]
        languages = [lang for lang in CANONICAL_ORDER if lang in self.canonical]
        languages += sorted(set(self.canonical) - set(CANONICAL_ORDER))
        return [
            {
                "lang": lang,
                "apis": " ".join(api for api in api_order if api in self.canonical[lang]),
            }
            for lang in languages
        ]

    def agent_rows(self):
        """Selected agent rows, in manifest order."""
        return [row for row in suites.agent_suites() if row["name"] in self.agents]


def _classify(raw: str, selection: Selection) -> str:
    """Apply the rules to one path, update `selection`, and say what happened."""
    path = PurePosixPath(raw)
    text = str(path)

    if _inert(path):
        return "nothing: no suite reads Markdown or Dockerfiles"

    if text in WIDE_PATHS:
        selection.add_wide()
        return "wide set: every leg depends on it"

    if text.startswith(HARNESS):
        if text.startswith(HARNESS_LINT_ONLY):
            return "nothing: only the lint job reads it"
        if text.startswith(HARNESS_VARIABLES) and path.parent == PurePosixPath(HARNESS_VARIABLES):
            stem = path.stem
            if stem == "quickstarts":
                for api, row in _canonical_rows().items():
                    selection.add_canonical(api, row["languages"])
                return "every canonical leg: the canonical suites' data"
            for row in suites.agent_suites():
                if row["data"] == stem:
                    selection.agents.add(row["name"])
                    return f"agent suite {row['name']}: its data module"
        selection.add_wide()
        return "wide set: harness code every leg runs"

    for directory, row in _agent_dirs():
        if text.startswith(directory):
            selection.agents.add(row["name"])
            return f"agent suite {row['name']}"

    canonical = _canonical_rows()
    parts = path.parts
    if len(parts) >= 2 and parts[0] in canonical:
        row = canonical[parts[0]]
        if len(parts) >= 3 and parts[1] in row["languages"]:
            selection.add_canonical(row["api"], (parts[1],))
            return f"canonical {row['api']} in {parts[1]}"
        selection.add_canonical(row["api"], row["languages"])
        return f"canonical {row['api']} in every language"

    return "nothing: no registered suite covers it"


def select(changed_paths) -> Selection:
    selection = Selection()
    for raw in changed_paths:
        raw = raw.strip()
        if not raw:
            continue
        selection.reasons.append((raw, _classify(raw, selection)))
    return selection


def wide() -> Selection:
    selection = Selection()
    selection.add_wide()
    return selection
