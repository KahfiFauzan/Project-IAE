FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY route_service.py ./
COPY templates/ ./templates/
RUN mkdir -p /app/databases && useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser
EXPOSE 5005
CMD ["python", "route_service.py"]
