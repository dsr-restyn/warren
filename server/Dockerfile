FROM python:3.11-slim AS base

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*

# Install Claude Code standalone binary
RUN curl -fsSL https://claude.ai/install.sh | bash

# Create non-root user
RUN useradd -m -s /bin/bash appuser

WORKDIR /app

COPY pyproject.toml .
COPY src/ src/
COPY entrypoint.sh .

RUN pip install --no-cache-dir .

USER appuser

EXPOSE 4030

ENTRYPOINT ["./entrypoint.sh"]
