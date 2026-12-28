"""Wake the worker in Azure with a note in a storage queue (ADR 0041).

The worker sleeps when there is nothing to do. Azure cannot look into our database, but it can
look into a storage queue, and it keeps a worker running while there is a note. The jobs
themselves stay in PostgreSQL. A note only says that there is work.
"""

import logging
import time
from dataclasses import dataclass
from xml.etree import ElementTree

import httpx
from azure.core.exceptions import AzureError

from terrascan import identity

logger = logging.getLogger(__name__)

QUEUE_URL = r"https://[a-z0-9]{3,24}\.queue\.core\.windows\.net/[a-z0-9][a-z0-9-]{1,61}[a-z0-9]"
SCOPE = "https://storage.azure.com/.default"
NOTE = "<QueueMessage><MessageText>work</MessageText></QueueMessage>"
NOTE_ENDS_S = 24 * 60 * 60  # so that a stuck job cannot keep a worker running for longer
# Azure hides a note for this long after notes(). Short, because Azure counts only visible notes
# when it decides if a worker is needed.
HIDDEN_S = 5
MAX_NOTES = 32  # the most that Azure gives at once
WAITS_S = (0.5, 1.0)  # between the attempts to leave a note
TIMEOUT_S = 5.0


class WakeError(RuntimeError):
    """The queue did not answer as expected. Never contains the answer or a token."""


@dataclass(frozen=True)
class Note:
    id: str
    receipt: str


class WakeQueue:
    def __init__(self, url: str, transport: httpx.BaseTransport | None = None) -> None:
        self._url = f"{url}/messages"
        self._http = httpx.Client(timeout=TIMEOUT_S, transport=transport, follow_redirects=False)

    def _ask(
        self, method: str, path: str = "", content: str | None = None, **params: str | int
    ) -> httpx.Response:
        try:
            token = identity.credential().get_token(SCOPE).token
            headers = {"Authorization": f"Bearer {token}", "x-ms-version": "2021-12-02"}
            answer = self._http.request(
                method, self._url + path, params=params, headers=headers, content=content
            )
        except (httpx.HTTPError, AzureError) as error:
            raise WakeError(type(error).__name__) from None
        if not (answer.is_success or (method == "DELETE" and answer.status_code == 404)):
            raise WakeError(f"HTTP {answer.status_code}")
        return answer

    def ring(self) -> bool:
        """Leave a note. Call it after the job is stored. False when it did not work."""
        for wait in (*WAITS_S, None):
            try:
                self._ask("POST", content=NOTE, messagettl=NOTE_ENDS_S)
                return True
            except WakeError as error:
                logger.warning("could not wake the worker: %s", error)
            if wait is not None:
                time.sleep(wait)
        return False

    def notes(self) -> list[Note]:
        """The notes of now. They stay in the queue until drop()."""
        answer = self._ask("GET", numofmessages=MAX_NOTES, visibilitytimeout=HIDDEN_S)
        try:
            root = ElementTree.fromstring(answer.content)  # noqa: S314 - from Azure, over TLS
        except ElementTree.ParseError:
            raise WakeError("not a list of messages") from None
        return [
            Note(item.findtext("MessageId", ""), item.findtext("PopReceipt", ""))
            for item in root.iter("QueueMessage")
        ]

    def drop(self, notes: list[Note]) -> None:
        """Take these notes away, but not the ones that came later."""
        for note in notes:
            self._ask("DELETE", f"/{note.id}", popreceipt=note.receipt)
