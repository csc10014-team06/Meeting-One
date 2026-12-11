"""Check real API responses against docs/openapi.yaml: the status code is documented and a JSON body matches its schema.

test_contract.py only compares paths, methods and success codes. This module checks what the server actually sends,
so a renamed or missing field breaks a backend test instead of the frontend (whose types come from openapi.yaml).
conftest.py patches TestClient.request with `checking_client` for every test.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from backend.settings import ROOT

PREFIX = "/api/v1"
METHODS = ("get", "post", "put", "patch", "delete")
DOC = ROOT / "docs" / "openapi.yaml"


def _retrieve(uri: str) -> Resource:
    """Load an external $ref such as schemas/transcript.schema.json (resolved next to openapi.yaml)."""
    path = Path(url2pathname(urlparse(uri).path))  # "/home/x" on Linux/macOS, "/C:/x" -> "C:\\x" on Windows
    return Resource.from_contents(json.loads(path.read_text(encoding="utf-8")), default_specification=DRAFT202012)


@lru_cache(maxsize=1)
def _contract() -> tuple[dict, list[tuple[str, str, re.Pattern, dict]]]:
    doc = yaml.safe_load(DOC.read_text(encoding="utf-8"))
    routes = []
    for path, item in doc["paths"].items():
        rx = re.compile("^" + PREFIX + re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(path)) + "$")
        for method, op in item.items():
            if method in METHODS:
                routes.append((method.upper(), path, rx, op))
    return doc, routes


@lru_cache(maxsize=None)
def _validator(method: str, path: str, status: str) -> Draft202012Validator | None:
    doc, routes = _contract()
    op = next(op for m, p, _, op in routes if m == method and p == path)
    resp = op["responses"][status]
    if "$ref" in resp:  # "#/components/responses/Error"
        resp = doc["components"]["responses"][resp["$ref"].rsplit("/", 1)[-1]]
    schema = resp.get("content", {}).get("application/json", {}).get("schema")
    if schema is None:
        return None
    root = {**schema, "$id": DOC.resolve().as_uri(), "components": doc["components"]}
    return Draft202012Validator(root, registry=Registry(retrieve=_retrieve))


def problems(method: str, url_path: str, status: int, content_type: str, body: bytes) -> list[str]:
    """What is wrong with one response; [] when it follows the contract or is not an /api/v1 route."""
    _, routes = _contract()
    route = next(((m, p) for m, p, rx, _ in routes if m == method and rx.match(url_path)), None)
    if route is None:
        return []  # not an API route (frontend files, /docs) or an unknown path, which test_contract.py covers
    op = next(op for m, p, _, op in routes if (m, p) == route)
    if str(status) not in op["responses"]:
        return [f"{method} {route[1]}: status {status} is not documented in docs/openapi.yaml"]
    validator = _validator(method, route[1], str(status))
    if validator is None or "json" not in content_type or not body:
        return []
    out = []
    for err in validator.iter_errors(json.loads(body)):
        where = "/" + "/".join(str(x) for x in err.absolute_path)
        out.append(f"{method} {route[1]} {status} at {where}: {err.message[:200]}")
    return out
