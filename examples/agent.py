#!/usr/bin/env python3
"""Example Personal Agent client connecting to Warren's proxy layer.

To run this example, install the websockets library:
    pip install websockets

Then run the agent:
    export WARREN_URL="ws://localhost:4030"
    export WARREN_SECRET="your-internal-secret"
    python agent.py
"""

import asyncio
import json
import os
import sys

try:
    import websockets
except ImportError:
    print("Error: The 'websockets' library is required to run this example.")
    print("Please install it via: pip install websockets")
    sys.exit(1)


async def run_agent():
    warren_url = os.environ.get("WARREN_URL", "ws://localhost:4030").rstrip("/")
    secret = os.environ.get("WARREN_SECRET", "your-internal-secret")

    # Connect with authorization token in the query params
    ws_url = f"{warren_url}/api/agent/ws?token={secret}"
    print(f"Connecting to Warren Proxy at {warren_url}/api/agent/ws...")

    try:
        async with websockets.connect(ws_url) as ws:
            print("Successfully connected! Awaiting sessions...")

            async for message_raw in ws:
                message = json.loads(message_raw)
                kind = message.get("kind")
                session_id = message.get("session_id")
                payload = message.get("payload", {})

                print(f"\n[{kind.upper()}] Session: {session_id}")
                if "message" in payload:
                    print(f"User Prompt: {payload['message']}")

                if kind in ("new_session", "user_message"):
                    # Process the prompt in a background task so we don't block
                    # receiving other messages (like cancellations)
                    asyncio.create_task(handle_prompt(ws, session_id, payload.get("message", "")))
                elif kind == "cancel":
                    print(f"Cancellation requested for session {session_id}!")

    except ConnectionRefusedError:
        print("Could not connect to Warren server. Make sure it is running and accessible.")
    except websockets.exceptions.ConnectionClosedOK:
        print("Connection closed cleanly by server.")
    except Exception as e:
        print(f"Error: {e}")


async def send_event(ws, session_id, kind, data):
    """Utility to build and send a protocol-compliant BackendEvent frame."""
    frame = {
        "kind": kind,
        "session_id": session_id,
        "data": {
            "type": kind,
            **data
        }
    }
    await ws.send(json.dumps(frame))


async def handle_prompt(ws, session_id, prompt):
    """Simulates agent execution with progress checklist, tool logs, and streaming response."""
    print(f"Processing prompt for session {session_id}...")

    # 1. Update status to working (yellow light on R1)
    await send_event(ws, session_id, "status", {"state": "working"})

    # 2. Show typing indicator
    await send_event(ws, session_id, "typing", {"is_typing": True})
    await asyncio.sleep(0.5)

    # 3. Stream step-by-step checklist setup
    steps = [
        "[STEP:1/3:running] Checking home directory contents",
        "[STEP:2/3:pending] Resolving file paths",
        "[STEP:3/3:pending] Compiling analysis report"
    ]
    await send_event(ws, session_id, "text", {"content": "\n".join(steps)})
    await asyncio.sleep(1.0)

    # 4. Log a simulated tool execution
    await send_event(ws, session_id, "tool", {
        "tool": "list_directory",
        "summary": "Listing files in /home/user"
    })
    await asyncio.sleep(1.0)

    # Update step checklist (step 1 done, step 2 running)
    steps = [
        "[STEP:1/3:done] Checking home directory contents",
        "[STEP:2/3:running] Resolving file paths",
        "[STEP:3/3:pending] Compiling analysis report"
    ]
    await send_event(ws, session_id, "text", {"content": "\n".join(steps)})
    await asyncio.sleep(1.0)

    # 5. Log another simulated tool
    await send_event(ws, session_id, "tool", {
        "tool": "resolve_path",
        "summary": "Resolving config paths under /home/user/.config"
    })
    await asyncio.sleep(1.0)

    # Update checklist (step 2 done, step 3 running)
    steps = [
        "[STEP:1/3:done] Checking home directory contents",
        "[STEP:2/3:done] Resolving file paths",
        "[STEP:3/3:running] Compiling analysis report"
    ]
    await send_event(ws, session_id, "text", {"content": "\n".join(steps)})
    await asyncio.sleep(1.0)

    # 6. Stream final text chunk by chunk
    response_text = "I have successfully analyzed your home directory! Everything is configured correctly."
    chunk_size = 5
    accumulated_text = ""
    for i in range(0, len(response_text), chunk_size):
        chunk = response_text[i:i+chunk_size]
        accumulated_text += chunk
        
        # Combine the completed steps checklist with the text stream
        full_payload = "\n".join([
            "[STEP:1/3:done] Checking home directory contents",
            "[STEP:2/3:done] Resolving file paths",
            "[STEP:3/3:done] Compiling analysis report",
            "",
            accumulated_text
        ])
        await send_event(ws, session_id, "text", {"content": full_payload})
        await asyncio.sleep(0.1)

    # 7. Close typing indicator
    await send_event(ws, session_id, "typing", {"is_typing": False})

    # 8. Send final task result
    await send_event(ws, session_id, "result", {
        "summary": "Analysis report compiled: 2 issues resolved."
    })

    # 9. Update status back to waiting (green light on R1)
    await send_event(ws, session_id, "status", {"state": "waiting"})
    print(f"Finished processing session {session_id}.")


if __name__ == "__main__":
    try:
        asyncio.run(run_agent())
    except KeyboardInterrupt:
        print("\nAgent stopped.")
