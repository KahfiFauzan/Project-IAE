# syntax=docker/dockerfile:1

FROM python:3.11-slim AS base

# Set workdir for all stages
WORKDIR /app

# --- Builder stage: install dependencies into a venv ---
FROM base AS builder

# Install build dependencies (if any needed for pip install)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements.txt only (for better cache usage)
COPY --link requirements.txt ./

# Create venv and install dependencies using pip cache
RUN python -m venv .venv \
    && .venv/bin/pip install --upgrade pip \
    && .venv/bin/pip install -r requirements.txt

# --- Final stage: copy app and venv, set up non-root user ---
FROM base AS final

# Create non-root user and group
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser

# Copy venv from builder
COPY --from=builder /app/.venv /app/.venv

# Copy application code (excluding .env, .git, etc. via .dockerignore)
COPY --link route_service.py ./
COPY --link requirements.txt ./
COPY --link databases ./databases
COPY --link templates ./templates

# If you want to include the instance directory (for db), uncomment below
# COPY --link instance ./instance

# Set environment variables
ENV PATH="/app/.venv/bin:$PATH"
ENV FLASK_APP=route_service.py
ENV PYTHONUNBUFFERED=1

# Use non-root user
USER appuser

# Expose the port the app runs on
EXPOSE 5005

# Default command
CMD ["flask", "run", "--host=0.0.0.0", "--port=5005"]
