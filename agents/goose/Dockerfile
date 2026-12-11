FROM rust:1-slim-bookworm@sha256:e7e97f5b70b6b2ddad4aa07a235d2cf56863618ea254483aebf9e93fbac6f3bc AS build
WORKDIR /app
COPY Cargo.toml Cargo.lock ./
COPY src ./src
RUN cargo build --release --locked

FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e
RUN apt-get update \
    && apt-get install -y --no-install-recommends bzip2 ca-certificates curl libdbus-1-3 libxcb1 \
    && rm -rf /var/lib/apt/lists/*
# The Goose CLI the quickstart drives, pinned to the version its README documents.
# The installer comes from a fixed release, not the moving `stable` one, and is
# checked against its SHA-256 before it runs.
RUN curl -fsSL https://github.com/aaif-goose/goose/releases/download/v1.63.0/download_cli.sh -o /tmp/download_cli.sh \
    && echo "710f208cf0225ac330f71cc1540d36b10a6be7a850334b5ec4770fe96fbc57c4  /tmp/download_cli.sh" | sha256sum -c - \
    && CONFIGURE=false GOOSE_VERSION=v1.54.0 GOOSE_BIN_DIR=/usr/local/bin bash /tmp/download_cli.sh \
    && rm /tmp/download_cli.sh
COPY --from=build /app/target/release/goose-release-manager /app/target/release/crash_test /usr/local/bin/
WORKDIR /app
# Goose keeps its sessions under /root/.local/share/goose. Mount a volume there so
# a restarted container can resume the session an interrupted turn was in.
VOLUME /root/.local/share/goose
EXPOSE 8001
CMD ["goose-release-manager"]
