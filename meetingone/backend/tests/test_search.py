"""GET /search. OWNER: the Search member: replace these contract-stub tests with the real ones.

The real tests must cover: diacritics ("nhat" finds "Nhật"), only meetings I host or take part in (also in `total`),
a segment edited by the host found by its new text, a deleted meeting gone from the results, odd input
(quotes, AND/OR/NEAR, "*") never a 500, `q` shorter than 2 characters -> 422.
"""
from backend.tests.conftest import signup

A = "/api/v1"


def test_search_needs_sign_in(client):
    assert client.get(f"{A}/search", params={"q": "ngân sách"}).status_code == 401


def test_search_validates_q(client):
    signup(client, "a@b.vn", "Long")
    assert client.get(f"{A}/search", params={"q": "a"}).status_code == 422


def test_search_is_a_stub_until_the_feature_merges(client):
    signup(client, "a@b.vn", "Long")
    r = client.get(f"{A}/search", params={"q": "ngân sách"})
    assert r.status_code == 501
    assert r.json()["error"]["code"] == "not_implemented"
