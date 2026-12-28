"""Deleting an account (ADR 0043).

There is no id in the path, so nobody can ask for the account of somebody else.
"""

import logging

from fastapi import APIRouter, Request
from sqlalchemy import delete, insert, select, update

from terrascan.api.auth import SignedIn
from terrascan.api.db import Db
from terrascan.api.jobs import FINISHED, lock_job_creation
from terrascan.db.models import Job, JobTile, RemovedJob, User

logger = logging.getLogger(__name__)
router = APIRouter(tags=["profile"])


@router.post("/account/delete", status_code=204)
def delete_account(sessions: Db, user: SignedIn, request: Request) -> None:
    """Delete everything of the user at once, except the files of the maps.

    The API may only read files, so it leaves a list for the worker. The sign-in itself is at
    Microsoft. Whoever uses it again starts with an empty account.
    """
    jobs = select(Job.id).where(Job.user_id == user.id)
    with sessions() as db, db.begin():
        lock_job_creation(db)  # so that the limits always count these jobs
        # First the tasks and then the jobs, the same order as in the worker. Deleting the user
        # would lock them the other way round.
        db.execute(
            update(JobTile)
            .where(JobTile.job_id.in_(jobs), JobTile.status.in_(("pending", "retry", "claimed")))
            .values(status="cancelled", lease_until=None)
        )
        db.execute(
            update(Job)
            .where(Job.user_id == user.id, Job.status.not_in(FINISHED))
            .values(status="cancelled", merge_lease_until=None)
        )
        removed = db.execute(
            insert(RemovedJob).from_select(
                ["job_id", "created_at"],
                select(Job.id, Job.created_at).where(Job.user_id == user.id),
            )
        )
        db.execute(delete(User).where(User.id == user.id))
        count: int = removed.rowcount  # type: ignore[attr-defined]
    logger.info("account deleted, with %d jobs", count)
    wake = request.app.state.wake
    if count and wake is not None and not wake.ring():
        logger.warning("the files stay until something else wakes the worker")
