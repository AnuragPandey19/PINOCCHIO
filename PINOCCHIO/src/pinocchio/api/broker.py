"""Real-time Event Broker for PINOCCHIO Assessment Execution.

Provides asynchronous event broadcasting and Server-Sent Events (SSE) streaming
for live pipeline monitoring:
- Stage transitions (START, COMPLETE, FAIL)
- Incremental execution logs
- Token consumption updates
- Jury opinions and final policy decisions
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from typing import Any, AsyncGenerator, Dict, List, Set

logger = logging.getLogger(__name__)


class ExecutionEventBroker:
    """Pub/Sub broker routing live execution events to connected SSE and WebSocket clients."""

    def __init__(self) -> None:
        self._listeners: Dict[str, Set[asyncio.Queue]] = defaultdict(set)
        self._history: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def subscribe(self, assessment_id: str) -> AsyncGenerator[str, None]:
        """Subscribes to live events for an assessment and yields SSE formatted data."""
        queue: asyncio.Queue = asyncio.Queue()
        async with self._lock:
            self._listeners[assessment_id].add(queue)
            # Replay existing events for newly connected client
            existing_events = list(self._history[assessment_id])

        for event in existing_events:
            yield f"data: {json.dumps(event)}\n\n"

        try:
            while True:
                event = await queue.get()
                yield f"data: {json.dumps(event)}\n\n"
                if event.get("type") in ("assessment_completed", "assessment_failed", "assessment_cancelled"):
                    break
        except asyncio.CancelledError:
            pass
        finally:
            async with self._lock:
                self._listeners[assessment_id].discard(queue)
                if not self._listeners[assessment_id]:
                    del self._listeners[assessment_id]

    async def publish(self, assessment_id: str, event_type: str, payload: Dict[str, Any]) -> None:
        """Publishes an event to all active listeners and stores in execution history."""
        event = {
            "assessment_id": assessment_id,
            "type": event_type,
            "payload": payload,
            "timestamp": payload.get("timestamp"),
        }

        async with self._lock:
            self._history[assessment_id].append(event)
            # Keep at most 500 events in active memory
            if len(self._history[assessment_id]) > 500:
                self._history[assessment_id] = self._history[assessment_id][-500:]
            listeners = list(self._listeners.get(assessment_id, set()))

        for q in listeners:
            await q.put(event)


# Global singleton broker
global_event_broker = ExecutionEventBroker()
