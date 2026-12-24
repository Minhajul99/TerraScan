"""Live job status as Server-Sent Events (ADR 0009).

The client reads the stream with fetch, so the token is in a header and never in the URL.
"""

import asyncio
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from sse_starlette import EventSourceResponse, ServerSentEvent
from starlette.concurrency import run_in_threadpool

from terrascan.api.auth import CurrentUser, SignedIn
from terrascan.api.db import Db, Sessions
from terrascan.api.errors import ApiError
from terrascan.api.jobs import FINISHED, JobOut, describe, owned_job

POLL_S = 1.0
PING_S = 15
MAX_STREAM_S = 1800.0  # the client connects again after this
MAX_STREAMS_PER_USER = 4

router = APIRouter(tags=["jobs"])


def _load(sessions: Sessions, job_id: uuid.UUID, user: CurrentUser) -> JobOut:
    with sessions() as db:
        return describe(db, owned_job(db, job_id, user))


async def _changes(
    sessions: Sessions, first: JobOut, user: CurrentUser, open_streams: Counter[uuid.UUID]
) -> AsyncIterator[ServerSentEvent]:
    """The job now, then again after every change, until it is finished."""
    # Never longer than the token: signing out must end access.
    end = time.time() + MAX_STREAM_S
    if user.expires is not None:
        end = min(end, user.expires)
    # Counted here and not in the route: a stream that never starts must not count.
    open_streams[user.id] += 1
    try:
        sent = ""
        job = first
        while True:
            data = job.model_dump_json()
            if data != sent:
                yield ServerSentEvent(data=data, event="job")
                sent = data
            if job.status in FINISHED or time.time() >= end:
                return
            await asyncio.sleep(POLL_S)
            job = await run_in_threadpool(_load, sessions, first.id, user)
    finally:
        open_streams[user.id] -= 1
        if open_streams[user.id] <= 0:
            del open_streams[user.id]


@router.get("/jobs/{job_id}/events", response_class=EventSourceResponse)
async def follow_job(
    job_id: uuid.UUID, sessions: Db, user: SignedIn, request: Request
) -> EventSourceResponse:
    """Sends a `job` event with the same content as GET /jobs/{job_id} after every change."""
    first = await run_in_threadpool(_load, sessions, job_id, user)
    open_streams: Counter[uuid.UUID] = request.app.state.open_streams
    if open_streams[user.id] >= MAX_STREAMS_PER_USER:
        raise ApiError(429, "too_many_streams", "Close another live view first.")
    return EventSourceResponse(_changes(sessions, first, user, open_streams), ping=PING_S)
