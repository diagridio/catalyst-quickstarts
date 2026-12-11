#!/usr/bin/env bash
set -e
# The CLI version CI tests against; the Diagrid CLI bump workflow updates it.
RELEASE_VERSION="$(tr -d '[:space:]' < "$(dirname "$0")/../.github/diagrid-cli-version")"
curl -fsSL https://downloads.diagrid.io/cli/install.sh | RELEASE_VERSION="$RELEASE_VERSION" bash
sudo mv ./diagrid /usr/local/bin
