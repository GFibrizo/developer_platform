FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY alembic.ini .
COPY migrations migrations
COPY developer_platform developer_platform
COPY tests tests
USER 65534
