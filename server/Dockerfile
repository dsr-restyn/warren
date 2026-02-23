FROM python:3.11-slim AS base

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*

# Install gosu for entrypoint user switching
RUN apt-get update && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/*

# Install uv
RUN curl -LsSf https://astral.sh/uv/install.sh | sh \
    && cp /root/.local/bin/uv /usr/local/bin/uv

# Install Claude Code standalone binary (installs to /root/.local/bin)
# then copy to /usr/local/bin so non-root appuser can run it
RUN curl -fsSL https://claude.ai/install.sh | bash \
    && cp /root/.local/bin/claude /usr/local/bin/claude

# Install Entire CLI (installs to /root/.local/bin)
# then copy to /usr/local/bin so non-root appuser can run it
RUN curl -fsSL https://entire.io/install.sh | bash \
    && cp /root/.local/bin/entire /usr/local/bin/entire

# Add GitHub SSH host key
RUN mkdir -p /root/.ssh && ssh-keyscan github.com >> /root/.ssh/known_hosts

# Create non-root user
RUN useradd -m -s /bin/bash appuser
RUN mkdir -p /home/appuser/.ssh && cp /root/.ssh/known_hosts /home/appuser/.ssh/known_hosts && chown -R appuser:appuser /home/appuser/.ssh

# Ensure data directory exists with correct ownership for the named volume
RUN mkdir -p /data && chown appuser:appuser /data

WORKDIR /app

COPY server/pyproject.toml .
COPY server/uv.lock .
COPY server/src/ src/
COPY server/entrypoint.sh .
COPY creation/ creation/

RUN uv sync --no-dev --frozen \
    && chown -R appuser:appuser /app/.venv

EXPOSE 4030

ENTRYPOINT ["./entrypoint.sh"]
