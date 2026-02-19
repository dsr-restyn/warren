# Session Context

## User Prompts

### Prompt 1

Implement the following plan:

# Admin API endpoint for commands config

## Context

Warren's `config.yaml` contains the `commands` section (actions + templates) for the command palette. Currently updating it requires SSH into the server and editing the file manually. Adding an admin-gated `PUT /config/commands` endpoint lets the user update commands via API without server access.

## Existing Patterns

- Admin endpoints use `require_admin` dependency checking `?admin_token=` query param (`app.p...

### Prompt 2

commit this, also it seems auto-deploy has stopped working. It was working when we first started working on warren but i've had to deploy manually twice now

