"""Short database sessions for the routes.

Routes open a session themselves and close it before they answer. A session from a FastAPI
dependency would stay open while an event stream or a map tile is sent.
"""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

Sessions = sessionmaker[Session]


def get_sessions(request: Request) -> Sessions:
    sessions: Sessions = request.app.state.sessions
    return sessions


Db = Annotated[Sessions, Depends(get_sessions)]
