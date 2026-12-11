"""Fuzzing: hostile or broken input must give a defined error, never a crash.

- decoder: random bytes, truncated frames and bit-flipped frames;
- XML reader: random mutations of a valid dialect, external entities (XXE) and
  entity-expansion bombs;
- studio API (what the hosted studio exposes): random JSON to every endpoint;
- `mavforge check`: hostile XML through its lxml-based locator.
"""

import json
import os

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mavforge.api import ROUTES, ApiError, Raw, dispatch
from mavforge.codec import DecodeError, decode, encode, sample_values
from mavforge.registry import Registry
from mavforge.xmlio import DialectParseError, load_dialect, parse_dialect_string, to_xml

THOROUGH = os.environ.get("MAVFORGE_HYPOTHESIS") == "thorough"
SETTINGS = settings(max_examples=3000 if THOROUGH else 200, deadline=None,
                    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much])
EXAMPLE = os.path.join(os.path.dirname(__file__), "..", "examples", "drone_health.xml")
D = load_dialect(EXAMPLE)
M = D.messages[0]
MSGS = {M.id: M}
FRAME = encode(M, sample_values(M, {e.name: e for e in D.enums})).data
XML = open(EXAMPLE).read()


# ---------------------------------------------------------------- decoder

@SETTINGS
@given(st.binary(max_size=300))
def test_decode_random_bytes(data):
    try:
        out = decode(data, MSGS)
    except DecodeError:
        return
    assert isinstance(out, dict) and "msgid" in out


@SETTINGS
@given(st.integers(0, len(FRAME) * 8 - 1), st.integers(0, len(FRAME)))
def test_decode_bit_flips_and_truncation(bit, cut):
    data = bytearray(FRAME)
    data[bit // 8] ^= 1 << (bit % 8)
    for frame in (bytes(data), FRAME[:cut]):
        try:
            out = decode(frame, MSGS)
        except DecodeError:
            continue
        if out.get("known") and frame != FRAME:
            # a flipped bit must never pass the checksum unnoticed (except in the
            # 0xFD/0xFE start byte or a length that still frames correctly)
            assert out["crc_ok"] is False or frame[:1] != FRAME[:1] or len(frame) != len(FRAME)


# ---------------------------------------------------------------- XML reader

def _parse(text):
    try:
        return parse_dialect_string(text, "fuzz")
    except DialectParseError:
        return None


@SETTINGS
@given(st.data())
def test_xml_mutations(data):
    text = XML
    for _ in range(data.draw(st.integers(1, 6))):
        op = data.draw(st.sampled_from(["delete", "insert", "replace"]))
        i = data.draw(st.integers(0, len(text)))
        j = data.draw(st.integers(i, min(len(text), i + 40)))
        junk = data.draw(st.text(alphabet='<>/="\' &;abcxyz019-\n', max_size=12))
        text = (text[:i] + text[j:] if op == "delete" else
                text[:i] + junk + text[i:] if op == "insert" else text[:i] + junk + text[j:])
    d = _parse(text)
    if d is not None:
        to_xml(d)  # whatever parses must also serialise


def test_xml_external_entity_is_not_resolved(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET")
    xxe = f'''<?xml version="1.0"?>
<!DOCTYPE m [<!ENTITY x SYSTEM "file://{secret}">]>
<mavlink><messages><message id="300" name="M"><description>&x;</description>
<field type="uint8_t" name="a">a</field></message></messages></mavlink>'''
    d = _parse(xxe)
    assert d is None or "TOP-SECRET" not in json.dumps(d.to_dict())


def test_xml_entity_expansion_bomb_is_rejected():
    bomb = '<?xml version="1.0"?><!DOCTYPE m [<!ENTITY a "aaaaaaaaaa">' + "".join(
        f'<!ENTITY {chr(98 + i)} "{("&" + chr(97 + i) + ";") * 10}">' for i in range(8)) + \
        ']><mavlink><messages><message id="300" name="M"><description>&i;</description>' \
        '<field type="uint8_t" name="a">a</field></message></messages></mavlink>'
    d = _parse(bomb)
    assert d is None or len(d.messages[0].description) < 10_000_000


# ---------------------------------------------------------------- studio API

registry = Registry()
json_values = st.recursive(
    st.none() | st.booleans() | st.integers(-2**70, 2**70) | st.floats(allow_nan=False) | st.text(max_size=20),
    lambda c: st.lists(c, max_size=5) | st.dictionaries(st.text(max_size=12), c, max_size=5), max_leaves=25)

field_dicts = st.fixed_dictionaries({
    "name": st.one_of(st.text(max_size=10), st.integers(), st.none()),
    "type": st.one_of(st.sampled_from(["uint8_t", "float", "char[4]", "int16_t[3]", "double", "bogus", "uint8_t[0]",
                                       "uint8_t[999]", "char", ""]), st.integers(), st.none()),
}, optional={"extension": json_values, "units": json_values, "enum": json_values, "description": json_values})
message_dicts = st.fixed_dictionaries({
    "id": st.one_of(st.integers(-5, 2**25), st.text(max_size=5), st.none()),
    "name": st.one_of(st.from_regex(r"[A-Z_]{1,8}", fullmatch=True), st.text(max_size=8), st.integers()),
    "fields": st.one_of(st.lists(field_dicts, max_size=6), json_values),
}, optional={"description": json_values})
dialect_dicts = st.fixed_dictionaries({
    "name": st.one_of(st.from_regex(r"[a-z]{1,8}", fullmatch=True), st.text(max_size=8), st.integers()),
    "messages": st.one_of(st.lists(message_dicts, max_size=3), json_values),
}, optional={"includes": json_values, "enums": json_values, "version": json_values})
bodies = st.one_of(
    json_values,
    st.fixed_dictionaries({"dialect": dialect_dicts}, optional={
        "message": st.text(max_size=10), "values": json_values, "version": json_values, "hex": st.text(max_size=40),
        "xml": st.text(max_size=60), "old_xml": st.text(max_size=60), "new": json_values,
        "files": json_values, "languages": json_values, "sysid": json_values, "seq": json_values}),
)


@SETTINGS
@given(st.sampled_from(sorted(ROUTES)), bodies, st.dictionaries(st.text(max_size=8), st.text(max_size=8), max_size=2))
def test_api_never_crashes(route, body, query):
    method, name = route
    if name == "generate":
        return  # covered separately (slow: runs mavgen)
    try:
        out = dispatch(registry, method, name, query, body if method == "POST" else None)
    except ApiError as e:
        assert 400 <= e.status < 500, e.detail
        return
    if isinstance(out, Raw):
        assert out.media_type
    else:
        json.dumps(out)  # must be JSON-serialisable


@settings(max_examples=40 if not THOROUGH else 300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(dialect_dicts)
def test_api_generate_never_crashes(d):
    try:
        out = dispatch(registry, "POST", "generate", {}, {"dialect": d, "languages": ["Python"], "qgc": False})
    except ApiError as e:
        assert 400 <= e.status < 500, e.detail
        return
    assert isinstance(out, Raw) and out.content[:2] == b"PK"


# ---------------------------------------------------------------- mavforge check

def test_check_locator_ignores_external_entities(tmp_path):
    from mavforge import check
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET")
    f = tmp_path / "d.xml"
    f.write_text(f'''<?xml version="1.0"?>
<!DOCTYPE m [<!ENTITY x SYSTEM "file://{secret}">]>
<mavlink><messages><message id="0" name="M"><description>&x;</description>
<field type="uint8_t" name="a">a</field></message></messages></mavlink>''')
    text, code, results = check.run([str(f)], None, fmt="json")
    assert "TOP-SECRET" not in text


@pytest.mark.parametrize("tag", ["version", "dialect"])
def test_non_numeric_version_or_dialect_is_a_parse_error(tag):
    from mavforge.xmlio import DialectParseError, parse_dialect_string
    with pytest.raises(DialectParseError, match=tag):
        parse_dialect_string(f"<mavlink><{tag}>;0</{tag}></mavlink>")
