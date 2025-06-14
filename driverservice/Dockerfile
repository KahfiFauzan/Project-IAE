# syntax=docker/dockerfile:1

FROM python:3.11-slim AS base

# Set workdir for all stages
WORKDIR /app

# --- Builder stage: install dependencies into a venv ---
FROM base AS builder

# Install build dependencies (if any needed for pip install, e.g. gcc, libpq-dev, etc.)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements.txt only (for better cache usage)
COPY --link requirements.txt ./

# Create venv and install dependencies using pip cache
RUN python -m venv .venv \
    && .venv/bin/pip install --upgrade pip \
    && .venv/bin/pip install -r requirements.txt

# --- Final stage: copy app and venv, set up non-root user ---
FROM base AS final

# Create a non-root user and group
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser

# Copy venv from builder
COPY --from=builder /app/.venv /app/.venv

# Copy application code (excluding .env, .git, etc. via .dockerignore)
COPY --link driver_service.py ./
COPY --link requirements.txt ./
COPY --link templates ./templates
COPY --link databases ./databases

# Set environment variables
ENV PATH="/app/.venv/bin:$PATH"
ENV FLASK_APP=driver_service.py
ENV PYTHONUNBUFFERED=1

# Set permissions for non-root user
RUN chown -R appuser:appgroup /app

USER appuser

EXPOSE 5004

CMD ["python", "driver_service.py"]
