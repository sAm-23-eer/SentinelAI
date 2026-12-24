FROM golang:1.25-bookworm AS build
WORKDIR /src
COPY go.* ./
RUN go mod download
COPY *.go ./
RUN go test ./... && go build -o /payments .
FROM debian:bookworm-slim
COPY --from=build /payments /payments
USER 65532
ENTRYPOINT ["/payments"]
