ARG BASE_IMAGE=golang:1.24@sha256:d2d2bc1c84f7e60d7d2438a3836ae7d0c847f4888464e7ec9ba3a1339a1ee804
ARG RUNTIME_IMAGE=alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f

FROM --platform=$BUILDPLATFORM ${BASE_IMAGE} AS build-env
ARG TARGETOS
ARG TARGETARCH
WORKDIR /app

# Dependencies as their own layer, so a source edit does not re-download them.
COPY go.mod go.sum ./
RUN go mod download

COPY *.go ./
# CGO_ENABLED=0 for a static binary the runtime image needs no libc for.
RUN CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -o out/app .

FROM ${RUNTIME_IMAGE}
RUN adduser -D -u 10001 app
COPY --from=build-env /app/out/app /usr/local/bin/app
USER 10001
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/app"]
