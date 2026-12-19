FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS sdk
WORKDIR /suite
COPY infra/aws/requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt && pip check
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp/home PYTHONPATH=/suite/backend
USER 65534

FROM sdk AS package
USER root
ARG TARGETARCH
RUN python -c "import urllib.request; urllib.request.urlretrieve('https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/aws-emulator_1.0.1289-1_${TARGETARCH}.deb', '/emulator.deb')" && \
    case "$TARGETARCH" in \
      arm64) sum=c3e4937546d463551bda136ba0d9aba6e0cef8a0d5340e69c43e0b4dcb2b672c ;; \
      amd64) sum=fff85696686783d7634c92d1eb92edc8c412a70cc8e8c75b23ae871bcc5d451c ;; \
      *) exit 1 ;; \
    esac && echo "$sum  /emulator.deb" | sha256sum -c - && \
    dpkg-deb -x /emulator.deb /stage && rm /emulator.deb

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS backend-deps
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY backend/requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt

FROM sdk AS emulator
COPY --from=package /stage/opt/aws-emulator /opt/aws-emulator
ENV PATH="/opt/aws-emulator/bin:${PATH}"
RUN aws-emulator --version
COPY --from=backend-deps /usr/local/lib/python3.13/site-packages/ /usr/local/lib/python3.13/site-packages/
COPY backend/developer_platform/ backend/developer_platform/
COPY backend/alembic.ini backend/
COPY backend/migrations/ backend/migrations/
COPY backend/tests/test_ecs.py ./
COPY infra/aws/*.py infra/aws/local.json ./
ENTRYPOINT ["timeout", "--kill-after=5s", "600s", "python"]
