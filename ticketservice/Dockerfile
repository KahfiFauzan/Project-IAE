# syntax=docker/dockerfile:1

FROM python:3.11-slim AS base

# Set workdir for all stages
WORKDIR /app

# --- Builder stage ---
FROM base AS builder

# Install build dependencies (if any needed for pip install, e.g. gcc, libpq-dev, etc.)
# For this requirements.txt, no native deps are strictly required, so we skip build-essential

# Copy only requirements.txt first for better cache usage
COPY --link requirements.txt ./

# Create venv and install dependencies using pip cache
RUN python -m venv .venv \
    && .venv/bin/pip install --upgrade pip \
    && .venv/bin/pip install -r requirements.txt

# --- Final stage ---
FROM base AS final

# Create a non-root user
RUN adduser --disabled-password --gecos '' appuser

# Copy app source code (excluding venv, .env, .git, etc. via .dockerignore)
COPY --link . .

# Copy the virtual environment from builder
COPY --from=builder /app/.venv /app/.venv

# Set environment variables
ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1

# Set permissions
RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 5003

CMD ["python", "ticket_service.py"]
