FROM python:3.13-slim
WORKDIR /fixture
COPY service.py .
ARG RELEASE
ENV RELEASE=${RELEASE} PYTHONUNBUFFERED=1
CMD ["python", "service.py"]
