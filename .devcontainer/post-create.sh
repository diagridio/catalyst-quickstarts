set -e
curl -fsSL https://downloads.diagrid.io/cli/install.sh | RELEASE_VERSION=v1.119.0 bash
sudo mv ./diagrid /usr/local/bin