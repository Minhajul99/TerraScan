"""Waking the worker with a note in a storage queue (ADR 0041)."""

import re
from typing import Any

import httpx
import pytest
from azure.core.credentials import AccessToken
from azure.core.exceptions import ClientAuthenticationError
from pydantic import ValidationError

from terrascan import identity, wake
from terrascan.wake import WakeError, WakeQueue
from terrascan.worker.settings import WakeSettings

URL = "https://terrascanfiles.queue.core.windows.net/wake"


class Azure:
    """A queue in memory."""

    def __init__(self) -> None:
        self.notes: dict[str, str] = {}  # id and receipt
        self.asked: list[httpx.Request] = []
        self.broken = 0  # how many requests fail

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        if self.broken:
            self.broken -= 1
            return httpx.Response(503, text="secret-detail")
        if request.method == "POST":
            self.notes[f"id-{len(self.asked)}"] = f"r+/{len(self.asked)}="
            return httpx.Response(201)
        if request.method == "GET":
            items = "".join(
                f"<QueueMessage><MessageId>{i}</MessageId><PopReceipt>{r}</PopReceipt>"
                "<MessageText>work</MessageText></QueueMessage>"
                for i, r in self.notes.items()
            )
            body = f"\ufeff<?xml version='1.0' encoding='utf-8'?><L>{items}</L>".encode()
            return httpx.Response(200, content=body)
        name = request.url.path.rpartition("/")[2]
        if self.notes.get(name) != request.url.params["popreceipt"]:
            return httpx.Response(404)
        del self.notes[name]
        return httpx.Response(204)


class Tokens:
    def get_token(self, *scopes: str, **_: Any) -> AccessToken:
        assert scopes == ("https://storage.azure.com/.default",)
        return AccessToken("the-token", 0)


@pytest.fixture
def azure(monkeypatch: pytest.MonkeyPatch) -> Azure:
    monkeypatch.setattr(identity, "credential", Tokens)
    monkeypatch.setattr(wake, "WAITS_S", (0.0, 0.0))
    return Azure()


@pytest.fixture
def queue(azure: Azure) -> WakeQueue:
    return WakeQueue(URL, httpx.MockTransport(azure))


def test_a_note_is_left_and_taken_away(queue: WakeQueue, azure: Azure) -> None:
    assert queue.notes() == []
    assert queue.ring()
    assert queue.ring()
    notes = queue.notes()
    assert len(notes) == 2
    queue.drop(notes)
    assert azure.notes == {}
    queue.drop(notes)  # another worker was faster


def test_a_note_says_nothing_and_ends_after_a_day(queue: WakeQueue, azure: Azure) -> None:
    queue.ring()
    sent = azure.asked[0]
    assert str(sent.url) == f"{URL}/messages?messagettl=86400"
    assert re.findall("<MessageText>(.*)</MessageText>", sent.content.decode()) == ["work"]
    assert sent.headers["Authorization"] == "Bearer the-token"
    assert "the-token" not in str(sent.url)


def test_a_short_problem_is_not_noticed(queue: WakeQueue, azure: Azure) -> None:
    azure.broken = 2
    assert queue.ring()
    assert len(azure.notes) == 1


def test_a_long_problem_is_reported(queue: WakeQueue, azure: Azure) -> None:
    azure.broken = 99
    assert not queue.ring()
    assert len(azure.asked) == 3
    with pytest.raises(WakeError, match="503") as error:
        queue.notes()
    assert "secret-detail" not in str(error.value)


def test_without_a_token_nothing_is_sent(
    queue: WakeQueue, azure: Azure, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: str) -> AccessToken:
        raise ClientAuthenticationError("secret-detail")

    monkeypatch.setattr(Tokens, "get_token", staticmethod(refuse))
    assert not queue.ring()
    with pytest.raises(WakeError) as error:
        queue.notes()
    assert "secret-detail" not in str(error.value)
    assert azure.asked == []


@pytest.mark.parametrize(
    "bad",
    [
        "http://terrascanfiles.queue.core.windows.net/wake",
        "https://terrascanfiles.queue.core.windows.net.evil.test/wake",
        "https://terrascanfiles.blob.core.windows.net/wake",
        "https://terrascanfiles.queue.core.windows.net/wake?sig=x",
        "https://terrascanfiles.queue.core.windows.net/",
    ],
)
def test_tokens_go_only_to_a_queue_in_azure(bad: str) -> None:
    with pytest.raises(ValidationError):
        WakeSettings.model_validate({"TERRASCAN_WAKE_QUEUE_URL": bad})


def test_no_queue_without_the_setting() -> None:
    assert WakeSettings.model_validate({}).wake_queue() is None
    assert WakeSettings.model_validate({"TERRASCAN_WAKE_QUEUE_URL": URL}).wake_queue()
