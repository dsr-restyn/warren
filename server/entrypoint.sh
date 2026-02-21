#!/bin/bash
set -e

# Fix volume permissions — Docker named volumes may be root-owned
# This runs as root before switching to appuser via gosu
if [ "$(id -u)" = "0" ]; then
    chown appuser:appuser /data
    # Ensure nanoclaw IPC dirs are writable by appuser (nanoclaw runs as root)
    mkdir -p /data/nanoclaw/ipc/warren/messages
    chown -R appuser:appuser /data/nanoclaw/ipc/warren
    exec gosu appuser "$0" "$@"
fi

# .ssh is mounted read-only from host — write known_hosts to /tmp instead
ssh-keyscan github.com > /tmp/known_hosts 2>/dev/null
export GIT_SSH_COMMAND="ssh -o UserKnownHostsFile=/tmp/known_hosts"

CONFIG="${WARREN_CONFIG:-config.yaml}"

if [ -f "$CONFIG" ]; then
    # Parse repos from config.yaml — clone missing, pull existing
    uv run python3 -c "
import yaml, subprocess, os
with open('$CONFIG') as f:
    cfg = yaml.safe_load(f) or {}
for name, repo in cfg.get('repos', {}).items():
    path = repo['path']
    git_url = repo.get('git_url', '')
    if not os.path.isdir(path) and git_url:
        print(f'Cloning {name} -> {path}')
        result = subprocess.run(['git', 'clone', git_url, path])
        if result.returncode != 0:
            print(f'Warning: failed to clone {name}, skipping')
    elif os.path.isdir(os.path.join(path, '.git')):
        print(f'Pulling {name}')
        result = subprocess.run(['git', '-C', path, 'pull', '--ff-only'])
        if result.returncode != 0:
            print(f'WARNING: fast-forward pull failed for {name} (history may have been rewritten)')
            subprocess.run(['git', '-C', path, 'fetch', 'origin'], check=False)
            diff = subprocess.run(
                ['git', '-C', path, 'diff', '--stat', 'HEAD'],
                capture_output=True, text=True,
            )
            if diff.stdout.strip():
                print(f'WARNING: discarding local changes in {name}:')
                print(diff.stdout)
            branch = subprocess.run(
                ['git', '-C', path, 'rev-parse', '--abbrev-ref', 'HEAD'],
                capture_output=True, text=True,
            ).stdout.strip() or 'main'
            subprocess.run(['git', '-C', path, 'reset', '--hard', f'origin/{branch}'], check=False)
            print(f'Reset {name} to origin/{branch}')
    else:
        print(f'Skipping {name} (exists={os.path.isdir(path)}, git_url={bool(git_url)})')
"
fi

exec uv run python -m warren "$@"
