"""mavforge.api is what both the FastAPI server and the in-browser studio call."""

import pytest

from mavforge.api import ApiError, Raw, dispatch
from mavforge.registry import Registry


def test_unknown_route_and_bad_body():
    r = Registry("/nonexistent")
    with pytest.raises(ApiError) as e:
        dispatch(r, "GET", "nope")
    assert e.value.status == 404
    with pytest.raises(ApiError) as e:
        dispatch(r, "POST", "validate", body=[1, 2])
    assert e.value.status == 422
    with pytest.raises(ApiError) as e:
        dispatch(r, "POST", "validate", body={})
    assert e.value.status == 422 and "dialect" in e.value.detail


def test_docs_and_generate_return_raw(example, registry):
    d = example.to_dict()
    html = dispatch(registry, "POST", "docs", {}, {"dialect": d})
    md = dispatch(registry, "POST", "docs", {"format": "md"}, {"dialect": d})
    assert isinstance(html, Raw) and html.media_type == "text/html" and "DRONE_HEALTH" in html.content
    assert md.media_type == "text/markdown"
    z = dispatch(registry, "POST", "generate", {}, {"dialect": d, "languages": ["Python"], "qgc": False})
    assert z.media_type == "application/zip" and z.filename == "drone_health.zip" and z.content[:2] == b"PK"


def test_meta_without_definitions():
    m = dispatch(Registry("/nonexistent"), "GET", "meta")
    assert m["definitions_available"] is False and "C" in m["languages"]
