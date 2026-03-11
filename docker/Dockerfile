# ── Stage 1: Base image ────────────────────────────────────────────────────────
FROM python:3.11-slim AS base

# Prevents Python from writing .pyc files and enables stdout/stderr flushing
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# System dependencies
#   - poppler-utils:    required by pdf2image for PDF→image conversion
#   - libgl1:           required by OpenCV (headless build still needs this)
#   - libglib2.0-0:     required by OpenCV
#   - wget / curl:      PaddleOCR downloads models on first run
RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils \
    libgl1 \
    libglib2.0-0 \
    wget \
    curl \
    && rm -rf /var/lib/apt/lists/*

# ── Stage 2: Dependencies ──────────────────────────────────────────────────────
FROM base AS deps

WORKDIR /install

COPY requirements.txt .
RUN pip install --prefix=/install/pkg -r requirements.txt

# ── Stage 3: Runtime ───────────────────────────────────────────────────────────
FROM base AS runtime

WORKDIR /app

# Copy installed packages from deps stage
COPY --from=deps /install/pkg /usr/local

# Copy application source
COPY . .

# Create storage directories
RUN mkdir -p storage/uploads storage/outputs

# Non-root user for security
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser
RUN chown -R appuser:appgroup /app
USER appuser

# Expose FastAPI port
EXPOSE 8000

# Default command (overridden in docker-compose for the worker service)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
