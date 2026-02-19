#!/bin/bash
set -e

# Ensure GitHub host key is present (volume mount may overwrite .ssh)
mkdir -p ~/.ssh
if ! grep -q github.com ~/.ssh/known_hosts 2>/dev/null; then
    ssh-keyscan github.com >> ~/.ssh/known_hosts 2>/dev/null
fi

CONFIG="${WARREN_CONFIG:-config.yaml}"

if [ -f "$CONFIG" ]; then
    # Parse repos from config.yaml — clone missing, pull existing
    python3 -c "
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
        subprocess.run(['git', '-C', path, 'pull', '--ff-only'], check=False)
    else:
        print(f'Skipping {name} (exists={os.path.isdir(path)}, git_url={bool(git_url)})')
"
fi

exec python -m warren "$@"
