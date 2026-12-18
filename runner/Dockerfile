FROM golang:1.24-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CGO_ENABLED=0 GOPROXY=off GOTOOLCHAIN=local
WORKDIR /runner
COPY fixture /template
RUN go build -trimpath -o /tmp/probe /template/main.go && mkdir /data && chown nobody /data && chmod -R a+rX /root/.cache/go-build && mv /root/.cache/go-build /cache && chown -R nobody /cache
ENV GOCACHE=/cache HOME=/data
COPY *.py ./
USER nobody
CMD ["python3","serve.py"]
