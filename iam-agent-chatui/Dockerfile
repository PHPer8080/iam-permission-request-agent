# IAM Agent ChatUI
FROM python:3.12-slim

# Environment variable settings
ENV PYTHONPATH=/app
ENV GOOGLE_CLOUD_LOCATION=us-central1
ENV CHAINLIT_HOST=0.0.0.0
# Setting to install uv into the system Python environment
ENV UV_PROJECT_ENVIRONMENT="/usr/local"

WORKDIR /app

# Install uv
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir uv

# Copy dependency configuration files (uv.lock is required to guarantee reproducibility)
# uv sync --frozen performs a reproducible install based on the uv.lock file
COPY pyproject.toml uv.lock ./

# Install dependencies only (Docker layer cache optimization)
RUN uv sync --frozen --no-dev --no-install-project

# Copy application code
COPY . .

# Create non-root user and set permissions
RUN groupadd --gid 1000 app && \
    useradd --uid 1000 --gid app --shell /bin/bash --create-home app && \
    chown -R app:app /app

# Switch to non-root user
USER app

# Expose port (Cloud Run default port 8080)
EXPOSE 8080

# Start Chainlit application
CMD ["chainlit", "run", "app.py", "--host", "0.0.0.0", "--port", "8080"]
