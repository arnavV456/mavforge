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


def test_budget_route(example, registry):
    d = example.to_dict()
    r = dispatch(registry, "POST", "budget", {}, {"dialect": d, "baud": 57600,
                                                  "rates": [{"message": "DRONE_HEALTH", "rate_hz": 5},
                                                            {"message": "ATTITUDE", "rate_hz": "10"}]})
    assert r["verdict"] == "ok" and {m["name"] for m in r["messages"]} == {"DRONE_HEALTH", "ATTITUDE"}
    for bad in ({"rates": []}, {"rates": [{"message": "ATTITUDE", "rate_hz": 0}]},
                {"rates": [{"message": "NOPE", "rate_hz": 1}]}, {"rates": [1]},
                {"rates": [{"message": "ATTITUDE", "rate_hz": 1}], "baud": [1]}):
        with pytest.raises(ApiError):
            dispatch(registry, "POST", "budget", {}, {"dialect": d, "baud": 57600, **bad})
    with pytest.raises(ApiError):  # no link speed
        dispatch(registry, "POST", "budget", {}, {"dialect": d, "rates": [{"message": "ATTITUDE", "rate_hz": 1}]})


def test_command_routes(registry):
    from mavforge.xmlio import load_dialect
    from pathlib import Path
    d = load_dialect(Path(__file__).parent / "fixtures" / "mf_test.xml").to_dict()
    cs = dispatch(registry, "POST", "commands", {}, {"dialect": d})
    assert cs[0]["name"] == "MAV_CMD_MF_SET_GAIN"
    r = dispatch(registry, "POST", "command", {}, {"dialect": d, "command": "MF_SET_GAIN", "params": {"gain": 3}})
    assert r["message"] == "COMMAND_LONG" and r["params"][0] == 3 and r["hex"].startswith("FD")
    for bad in ({"command": "NOPE"}, {"command": "MF_SET_GAIN", "params": [1]},
                {"command": "MF_SET_GAIN", "params": {"9": 1}}):
        with pytest.raises(ApiError):
            dispatch(registry, "POST", "command", {}, {"dialect": d, **bad})


def test_inspect_demo(registry):
    rep = dispatch(registry, "POST", "inspect_demo", {}, {})
    row = next(m for m in rep["messages"] if m["name"] == "DRONE_HEALTH")
    assert row["status"] == "crc-mismatch" and row["frames"] == 40
    assert rep["report"].startswith("demo.tlog (made up): ")
