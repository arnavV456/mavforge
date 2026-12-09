import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from mavforge.server import app  # noqa: E402

client = TestClient(app)


def test_meta():
    r = client.get("/api/meta").json()
    assert "float" in r["types"] and "C" in r["languages"]


def test_validate_xml_simulate(example):
    d = example.to_dict()
    v = client.post("/api/validate", json={"dialect": d}).json()
    assert v["summary"]["error"] == 0
    assert v["messages"]["DRONE_HEALTH"]["crc_extra"] >= 0
    assert "<mavlink>" in client.post("/api/xml", json={"dialect": d}).json()["xml"]
    s = client.post("/api/simulate", json={"dialect": d, "message": "DRONE_HEALTH", "values": {"cpu_load": 5}}).json()
    assert s["decoded"]["crc_ok"] and s["decoded"]["fields"]["cpu_load"] == 5
    dec = client.post("/api/decode", json={"dialect": d, "hex": s["hex"]}).json()
    assert dec["name"] == "DRONE_HEALTH"


def test_bad_values_are_400(example):
    r = client.post("/api/simulate", json={"dialect": example.to_dict(), "message": "DRONE_HEALTH", "values": {"cpu_load": 999}})
    assert r.status_code == 400 and "range" in r.json()["detail"]


def test_import_and_diff(example):
    from mavforge.xmlio import to_xml
    xml = to_xml(example)
    assert client.post("/api/import", json={"xml": xml, "name": "x"}).json()["dialect"]["messages"][0]["name"] == "DRONE_HEALTH"
    assert client.post("/api/import", json={"xml": "<nope"}).status_code == 400
    r = client.post("/api/diff", json={"old_xml": xml, "new": example.to_dict()}).json()
    assert r["verdict"] == "identical"


def test_generate_blocks_on_errors(example):
    d = example.to_dict()
    d["messages"][0]["fields"][0]["type"] = "bogus"
    assert client.post("/api/generate", json={"dialect": d}).status_code == 400


def test_index_served():
    assert "MAVForge" in client.get("/").text
