"""Buildings are never called destroyed or damaged (spec §8.2, §15.5, T-6.8)."""

import ast
import json
import re
from pathlib import Path

import terrascan
from terrascan.api.main import create_app
from terrascan.api.settings import ApiSettings
from terrascan.api.wording import CLASS_LABELS, DISCLAIMER, LIKELIHOOD

FORBIDDEN = re.compile(r"destroy|damaged|destruction", re.IGNORECASE)
API_DIR = Path(terrascan.__file__).parent / "api"


def test_the_api_schema_has_no_forbidden_word() -> None:
    settings = ApiSettings.model_validate(
        {
            "ENV": "local",
            "AUTH_DISABLED": True,
            "TERRASCAN_API_DATABASE_URL": "postgresql://api:x@127.0.0.1:1/terrascan",
        }
    )
    assert FORBIDDEN.findall(json.dumps(create_app(settings).openapi())) == []


def test_no_text_of_the_api_has_a_forbidden_word() -> None:
    """Also messages that are not in the schema. Docstrings and comments are not shown."""
    for path in API_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and node.body
            and isinstance(node.body[0], ast.Expr)
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert id(node) in docs or not FORBIDDEN.search(node.value), (path.name, node.value)


def test_likelihood_of_each_class() -> None:
    likely = {c for c, words in LIKELIHOOD.items() if words == "likely affected"}
    assert likely == {3, 4, 5}
    assert LIKELIHOOD[2] == "possibly affected"
    assert set(LIKELIHOOD) == set(CLASS_LABELS) - {1}
    assert DISCLAIMER == "Likely affected, from 10 m satellite data. Not a damage assessment."
