# GitShield backend - lightweight image.
# Adaption is the product default. Its project key (and the credential
# encryption key) are supplied at runtime, never baked into the image.
FROM python:3.11-slim AS runtime

WORKDIR /app

# Keep the image slim and reproducible
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Install runtime dependencies first for better layer caching
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy the backend package
COPY backend ./backend
COPY .env.example /app/.env.example

# Create the reports directory (the database lives in PostgreSQL)
RUN mkdir -p reports

ENV APP_ENV=production \
    AI_PROVIDER=adaption

EXPOSE 8000

# Run with the app dir pointed at backend/ so `app` is the top-level package
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "backend"]
