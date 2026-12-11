# The builder's Go must be at least the 1.26.4 go.mod asks for, which is what
# github.com/diagridio/go-ai v0.2.0 requires.
ARG BASE_IMAGE=golang:1.26@sha256:5f240956f965ebed294243ca174e775f8357e25d3a7bce8923d69c0909b08f7f
ARG RUNTIME_IMAGE=alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f

FROM --platform=$BUILDPLATFORM ${BASE_IMAGE} AS build-env
WORKDIR /app

# Dependencies as their own layer, so a source edit does not re-download them.
COPY go.mod go.sum ./
RUN go mod download

COPY . ./
# Built without `-tags offline` deliberately: the throwaway issuer is guarded by
# that tag, so these binaries cannot mint credentials they would then trust.
#
# CGO_ENABLED=0 for a static binary the runtime image needs no libc for.
RUN CGO_ENABLED=0 go build -o out/identity-agent . \
    && CGO_ENABLED=0 go build -o out/crm-server ./crm

FROM ${RUNTIME_IMAGE}
WORKDIR /app
EXPOSE 8006
COPY --from=build-env /app/out/ ./
ENTRYPOINT ["/app/identity-agent"]
