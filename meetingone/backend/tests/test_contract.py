"""The implemented API and docs/openapi.yaml cannot drift: same paths, methods and success status codes."""
import yaml

from backend.settings import ROOT

PREFIX = "/api/v1"


def _contract():
    doc = yaml.safe_load((ROOT / "docs" / "openapi.yaml").read_text(encoding="utf-8"))
    out = {}
    for path, item in doc["paths"].items():
        for method, op in item.items():
            if method in ("get", "post", "put", "patch", "delete"):
                out[(path, method)] = {c for c in op["responses"] if str(c).startswith("2")}
    return out


def _implemented(app):
    out = {}
    for path, item in app.openapi()["paths"].items():
        if not path.startswith(PREFIX) or path.endswith(("/docs", "/openapi.json")):
            continue
        for method, op in item.items():
            out[(path[len(PREFIX):], method)] = {c for c in op["responses"] if str(c).startswith("2")}
    return out


def test_paths_and_methods_match(app):
    contract, impl = _contract(), _implemented(app)
    assert sorted(set(contract) - set(impl)) == [], "in docs/openapi.yaml but not implemented"
    assert sorted(set(impl) - set(contract)) == [], "implemented but missing from docs/openapi.yaml"


def test_success_codes_match(app):
    contract, impl = _contract(), _implemented(app)
    wrong = {k: (sorted(impl[k]), sorted(contract[k])) for k in contract if k in impl and not impl[k] & contract[k]}
    assert wrong == {}, "success status code differs (implemented, contract)"
