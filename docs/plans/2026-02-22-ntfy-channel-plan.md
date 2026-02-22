# ntfy.sh Outbound Channel Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add an outbound-only ntfy.sh push notification channel to NanoClaw so users get phone/desktop notifications when agents complete, error, or finish scheduled tasks.

**Architecture:** New `NtfyChannel` class implements the `Channel` interface from `src/types.ts`. It's stateless HTTP — POSTs to `{server}/{topic}` with ntfy headers for title, priority, and tags. Enabled via `NTFY_TOPIC` env var.

**Tech Stack:** TypeScript, Node.js fetch API, ntfy.sh REST API

---

### Task 1: Create NtfyChannel with tests

**Files:**
- Create: `nanoclaw/src/channels/ntfy.ts`
- Create: `nanoclaw/src/channels/ntfy.test.ts`

**Step 1: Write the failing test**

Create `nanoclaw/src/channels/ntfy.test.ts`:

```typescript
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { NtfyChannel } from './ntfy.js';

describe('NtfyChannel', () => {
  let channel: NtfyChannel;

  beforeEach(() => {
    channel = new NtfyChannel({
      serverUrl: 'https://ntfy.sh',
      topic: 'warren-test',
    });
    global.fetch = vi.fn().mockResolvedValue({ ok: true });
  });

  it('has name "ntfy"', () => {
    expect(channel.name).toBe('ntfy');
  });

  it('isConnected returns true', () => {
    expect(channel.isConnected()).toBe(true);
  });

  it('ownsJid returns false for any jid', () => {
    expect(channel.ownsJid('anything')).toBe(false);
    expect(channel.ownsJid('warren:123')).toBe(false);
    expect(channel.ownsJid('whatsapp:456')).toBe(false);
  });

  it('sendMessage POSTs to ntfy topic', async () => {
    await channel.sendMessage('warren:session-1', 'Hello from agent');

    expect(fetch).toHaveBeenCalledWith('https://ntfy.sh/warren-test', {
      method: 'POST',
      headers: expect.objectContaining({
        'Content-Type': 'text/plain',
        'Title': expect.any(String),
      }),
      body: 'Hello from agent',
    });
  });

  it('sendMessage truncates long messages to 500 chars', async () => {
    const longMsg = 'x'.repeat(1000);
    await channel.sendMessage('warren:s1', longMsg);

    const call = (fetch as any).mock.calls[0];
    expect(call[1].body.length).toBeLessThanOrEqual(503); // 500 + "..."
  });

  it('sendMessage includes auth token when configured', async () => {
    const authed = new NtfyChannel({
      serverUrl: 'https://ntfy.sh',
      topic: 'warren-test',
      token: 'tk_secret',
    });
    await authed.sendMessage('warren:s1', 'test');

    const call = (fetch as any).mock.calls[0];
    expect(call[1].headers['Authorization']).toBe('Bearer tk_secret');
  });

  it('sendMessage does not throw on fetch failure', async () => {
    global.fetch = vi.fn().mockResolvedValue({ ok: false, status: 500 });
    await expect(channel.sendMessage('jid', 'msg')).resolves.not.toThrow();
  });
});
```

**Step 2: Run test to verify it fails**

Run: `cd nanoclaw && npx vitest run src/channels/ntfy.test.ts`
Expected: FAIL — `NtfyChannel` not found

**Step 3: Write the NtfyChannel implementation**

Create `nanoclaw/src/channels/ntfy.ts`:

```typescript
/**
 * ntfy.sh channel — outbound-only push notifications.
 *
 * Sends agent responses, errors, and task results as push notifications
 * via ntfy.sh's HTTP API. Stateless — no connection management needed.
 */

import { logger } from '../logger.js';
import type { Channel } from '../types.js';

export interface NtfyChannelOpts {
  serverUrl: string;
  topic: string;
  token?: string;
}

const MAX_BODY_LENGTH = 500;

export class NtfyChannel implements Channel {
  name = 'ntfy';
  private serverUrl: string;
  private topic: string;
  private token?: string;

  constructor(opts: NtfyChannelOpts) {
    this.serverUrl = opts.serverUrl.replace(/\/$/, '');
    this.topic = opts.topic;
    this.token = opts.token;
  }

  async connect(): Promise<void> {
    logger.info({ topic: this.topic }, 'ntfy channel ready');
  }

  async disconnect(): Promise<void> {}

  isConnected(): boolean {
    return true;
  }

  ownsJid(_jid: string): boolean {
    return false;
  }

  async sendMessage(_jid: string, text: string): Promise<void> {
    const body = text.length > MAX_BODY_LENGTH
      ? text.slice(0, MAX_BODY_LENGTH) + '...'
      : text;

    const headers: Record<string, string> = {
      'Content-Type': 'text/plain',
      'Title': 'Warren',
      'Priority': '3',
      'Tags': 'white_check_mark',
    };

    if (this.token) {
      headers['Authorization'] = `Bearer ${this.token}`;
    }

    try {
      await fetch(`${this.serverUrl}/${this.topic}`, {
        method: 'POST',
        headers,
        body,
      });
    } catch (err) {
      logger.warn({ err }, 'ntfy send failed (best-effort)');
    }
  }

  async sendProgress(_jid: string, tool: string, summary: string): Promise<void> {
    const headers: Record<string, string> = {
      'Content-Type': 'text/plain',
      'Title': `Warren — ${tool}`,
      'Priority': '1',
      'Tags': 'gear',
    };

    if (this.token) {
      headers['Authorization'] = `Bearer ${this.token}`;
    }

    try {
      await fetch(`${this.serverUrl}/${this.topic}`, {
        method: 'POST',
        headers,
        body: summary,
      });
    } catch (err) {
      logger.warn({ err }, 'ntfy progress send failed (best-effort)');
    }
  }
}
```

**Step 4: Run tests to verify they pass**

Run: `cd nanoclaw && npx vitest run src/channels/ntfy.test.ts`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add nanoclaw/src/channels/ntfy.ts nanoclaw/src/channels/ntfy.test.ts
git commit -m "feat: add ntfy.sh outbound notification channel"
```

---

### Task 2: Wire NtfyChannel into NanoClaw startup

**Files:**
- Modify: `nanoclaw/src/index.ts` (around line 474-481, after Warren channel init)

**Step 1: Add the ntfy channel initialization**

After the Warren channel block (line ~481), add:

```typescript
// ntfy.sh channel (optional — enabled via NTFY_TOPIC)
if (process.env.NTFY_TOPIC) {
  const { NtfyChannel } = await import('./channels/ntfy.js');
  const ntfyChannel = new NtfyChannel({
    serverUrl: process.env.NTFY_SERVER || 'https://ntfy.sh',
    topic: process.env.NTFY_TOPIC,
    token: process.env.NTFY_TOKEN,
  });
  channels.push(ntfyChannel);
  await ntfyChannel.connect();
}
```

**Step 2: Verify TypeScript compiles**

Run: `cd nanoclaw && npx tsc --noEmit`
Expected: No errors

**Step 3: Commit**

```bash
git add nanoclaw/src/index.ts
git commit -m "feat: wire ntfy channel into NanoClaw startup"
```

---

### Task 3: Add env vars to docker-compose

**Files:**
- Modify: `docker-compose.yml` (nanoclaw service environment block, line ~36)

**Step 1: Add ntfy env vars to nanoclaw service**

After `WHATSAPP_ENABLED=false`, add:

```yaml
      - NTFY_SERVER=${NTFY_SERVER:-https://ntfy.sh}
      - NTFY_TOPIC=${NTFY_TOPIC:-}
      - NTFY_TOKEN=${NTFY_TOKEN:-}
```

**Step 2: Commit**

```bash
git add docker-compose.yml
git commit -m "feat: add ntfy env vars to docker-compose"
```

---

### Task 4: Integration test — send a real notification

**Step 1: Test with curl first**

Pick a test topic and verify ntfy.sh is reachable:

```bash
curl -d "Warren ntfy test" https://ntfy.sh/warren-test-$(date +%s)
```

Expected: 200 OK, notification visible at `https://ntfy.sh/warren-test-*` in browser

**Step 2: Set env vars and restart**

Set `NTFY_TOPIC` in `.env` on the server and redeploy. Send a message to Warren — verify a push notification arrives on your phone (install the ntfy app and subscribe to your topic).

**Step 3: Commit any final tweaks**

```bash
git commit -m "chore: finalize ntfy integration"
```
