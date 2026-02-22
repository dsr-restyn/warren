"""Tests for SessionBus pub/sub."""

import pytest

from warren.bus import SessionBus


@pytest.fixture
def bus():
    return SessionBus()


@pytest.mark.asyncio
async def test_single_subscriber_receives_event(bus):
    q = bus.subscribe("s1")
    await bus.publish("s1", {"type": "text", "content": "hello"})
    event = q.get_nowait()
    assert event == {"type": "text", "content": "hello"}


@pytest.mark.asyncio
async def test_multiple_subscribers_receive_same_event(bus):
    q1 = bus.subscribe("s1")
    q2 = bus.subscribe("s1")
    await bus.publish("s1", {"type": "text", "content": "hello"})
    assert q1.get_nowait() == {"type": "text", "content": "hello"}
    assert q2.get_nowait() == {"type": "text", "content": "hello"}


@pytest.mark.asyncio
async def test_unsubscribe_stops_delivery(bus):
    q = bus.subscribe("s1")
    bus.unsubscribe("s1", q)
    await bus.publish("s1", {"type": "text", "content": "hello"})
    assert q.empty()


@pytest.mark.asyncio
async def test_publish_to_nonexistent_session_is_noop(bus):
    # Should not raise
    await bus.publish("nonexistent", {"type": "text"})


@pytest.mark.asyncio
async def test_different_sessions_are_isolated(bus):
    q1 = bus.subscribe("s1")
    q2 = bus.subscribe("s2")
    await bus.publish("s1", {"type": "text", "content": "for s1"})
    assert not q1.empty()
    assert q2.empty()


@pytest.mark.asyncio
async def test_has_subscribers(bus):
    assert not bus.has_subscribers("s1")
    q = bus.subscribe("s1")
    assert bus.has_subscribers("s1")
    bus.unsubscribe("s1", q)
    assert not bus.has_subscribers("s1")


@pytest.mark.asyncio
async def test_remove_session(bus):
    q = bus.subscribe("s1")
    bus.remove_session("s1")
    assert not bus.has_subscribers("s1")
    # Queue still exists but won't receive new events
    await bus.publish("s1", {"type": "text"})
    assert q.empty()
