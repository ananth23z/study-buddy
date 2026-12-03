# Container image for Azure Container Apps (API and ingest worker use the same image).
#   API:     default command below
#   Worker:  override the command with  python -m app.workers.ingest_worker
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /code

# Install dependencies first so Docker caches this layer between code changes.
COPY requirements.txt requirements-azure.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-azure.txt

COPY app ./app

# Run as a non-root user (safer).
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
