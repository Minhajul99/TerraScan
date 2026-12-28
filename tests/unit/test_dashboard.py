"""The dashboard reads our log messages, so both have to change together (T-8.8)."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DASHBOARD = (ROOT / "config" / "dashboard.json").read_text(encoding="utf-8")
SOURCES = ("api/jobs.py", "api/recovery.py", "worker/loop.py")


def test_the_dashboard_looks_for_words_that_are_logged() -> None:
    logged = " ".join((ROOT / "terrascan" / s).read_text(encoding="utf-8") for s in SOURCES)
    queries = [i["content"].get("query", "") for i in json.loads(DASHBOARD)["items"]]
    phrases = re.findall(r"(?:startswith|endswith|has|with) '([^']+)'", " ".join(queries))
    phrases += re.findall(r":(?:real|long) '([^']+)'", " ".join(queries))
    words = {word for phrase in phrases for word in re.findall(r"[a-z]+", phrase)}
    assert len(words) > 15
    assert {word for word in words if not re.search(rf"\b{word}\b", logged)} == set()


def test_the_dashboard_names_no_subscription() -> None:
    assert "RESOURCE_GROUP/providers/" in DASHBOARD
    assert "/subscriptions/" not in DASHBOARD
