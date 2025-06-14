# syntax=docker/dockerfile:1

FROM python:3.10-slim AS base

# Set working directory
WORKDIR /app

# --- Builder stage: install dependencies in a venv ---
FROM base AS builder

# Install build dependencies (if any needed for pip install, e.g. gcc, libpq-dev, etc.)
RUN apt-get update --no-install-recommends && \
    apt-get install -y --no-install-recommends build-essential && \
    rm -rf /var/lib/apt/lists/*

# Copy requirements.txt first for better cache utilization
COPY --link requirements.txt ./

# Create venv and install dependencies using pip cache
RUN python -m venv .venv \
    && .venv/bin/pip install --upgrade pip \
    && .venv/bin/pip install -r requirements.txt

# --- Final stage ---
FROM base AS final

# Create non-root user
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser

# Copy app source code (excluding venv, .env, .git, etc.)
COPY --link booking_service.py ./
COPY --link requirements.txt ./
COPY --link static ./static
COPY --link templates ./templates
COPY --link databases ./databases

# Copy the virtual environment from builder
COPY --from=builder /app/.venv /app/.venv

# Set environment variables
ENV PATH="/app/.venv/bin:$PATH"
ENV FLASK_APP=booking_service.py
ENV PYTHONUNBUFFERED=1

# Set permissions
RUN chown -R appuser:appgroup /app

USER appuser

EXPOSE 5001

# Run database migration and start the app
CMD ["python", "booking_service.py"]
