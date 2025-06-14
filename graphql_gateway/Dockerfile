# syntax=docker/dockerfile:1

FROM python:3.11-slim AS base

# Set environment variables for Python
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Builder stage: install dependencies into a venv
FROM base AS builder

# Install build dependencies (if any needed for pip install)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Create virtual environment
RUN python -m venv /app/.venv

# Copy requirements.txt only (for better cache usage)
COPY --link requirements.txt ./

# Install dependencies into the venv using pip cache
RUN --mount=type=cache,target=/root/.cache/pip \
    .venv/bin/pip install --upgrade pip && \
    .venv/bin/pip install -r requirements.txt

# Final stage: copy app and venv, set up non-root user
FROM base AS final

# Create a non-root user and group
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser

WORKDIR /app

# Copy virtual environment from builder
COPY --from=builder /app/.venv /app/.venv

# Copy application code and templates
COPY --link app.py ./
COPY --link schema.graphql ./
COPY --link templates/ ./templates/

# Set environment so venv is used
ENV PATH="/app/.venv/bin:$PATH"

# Switch to non-root user
USER appuser

EXPOSE 5000

CMD ["python", "app.py"]
