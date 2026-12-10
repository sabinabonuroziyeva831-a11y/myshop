# C bosqichi: ko'p bosqichli qurish (multi-stage build)

# --- 1-bosqich: kompilyatsiya (to'liq Go vositalari, ~800 MB) ---
FROM golang:1.22 AS build
WORKDIR /src
COPY go.mod ./
COPY main.go ./
RUN CGO_ENABLED=0 GOOS=linux go build -ldflags="-s -w" -o /out/inventory .

# --- 2-bosqich: yakuniy image (faqat bajariladigan fayl) ---
FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/inventory /inventory
EXPOSE 8080
USER nonroot:nonroot
ENTRYPOINT ["/inventory"]
