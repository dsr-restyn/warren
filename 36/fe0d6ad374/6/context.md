# Session Context

## User Prompts

### Prompt 1

Implement the following plan:

# Auto-Mount Repos + Proper Agent Context

## Context

NanoClaw agent containers (especially Warren sessions) make poor coding decisions because:
1. **No repo access** — agents can't see the code they're modifying
2. **Wrong persona** — agents inherit the "Andy" chatbot persona with WhatsApp formatting rules
3. **No architecture context** — Warren's CLAUDE.md lacks R1 constraints, event flow docs, and coding guidelines

The fix: NanoClaw already fetches Warre...

### Prompt 2

Can you explain to me how groups work exactly?

### Prompt 3

Okay great so Warren as a communication channel gets its own "group", while we propose groups AND repos get their own claude.md

### Prompt 4

commit this

