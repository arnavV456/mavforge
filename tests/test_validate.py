from mavforge.model import Dialect, Enum, EnumEntry, Field, Message
from mavforge.validate import suggest_ids, validate


def codes(d, registry=None):
    return {x.code for x in validate(d, registry)}


def test_example_is_clean(example, registry):
    assert not [x for x in validate(example, registry) if x.severity == "error"]


def test_conflict_with_included_message(registry):
    d = Dialect("x", includes=["common.xml"], messages=[Message(0, "MY_MSG", "d", [Field("a", "uint8_t")])])
    assert "MSG_ID_CONFLICT" in codes(d, registry)


def test_upstream_only_conflict_is_warning(registry):
    d = Dialect("x", includes=["common.xml"], messages=[Message(42000, "MY_MSG", "d", [Field("a", "uint8_t")])])
    diags = {x.code: x for x in validate(d, registry)}
    assert diags["MSG_ID_UPSTREAM"].severity == "warning"
    assert "icarous" in diags["MSG_ID_UPSTREAM"].message.lower()


def test_name_conflict(registry):
    d = Dialect("x", includes=["common.xml"], messages=[Message(43001, "HEARTBEAT", "d", [Field("a", "uint8_t")])])
    assert "MSG_NAME_CONFLICT" in codes(d, registry)


def test_field_rules():
    d = Dialect("x", messages=[Message(43001, "M", "d", [
        Field("class", "uint8_t"), Field("a", "uint8_t"), Field("a", "uint8_t"),
        Field("b", "float24"), Field("c", "float", units="furlongs"), Field("Bad", "uint8_t"),
    ])])
    c = codes(d)
    assert {"FIELD_NAME_RESERVED", "FIELD_DUPLICATE", "FIELD_TYPE_INVALID", "UNITS_UNKNOWN", "FIELD_NAME_STYLE"} <= c
    assert next(x for x in validate(d) if x.code == "UNITS_UNKNOWN").severity == "warning"


def test_payload_limits():
    d = Dialect("x", messages=[Message(43001, "M", "d", [Field("a", "double[32]"), Field("b", "uint8_t")])])
    assert "PAYLOAD_TOO_LARGE" in codes(d)
    d = Dialect("x", messages=[Message(43001, "M", "d", [Field(f"f{i}", "uint8_t") for i in range(65)])])
    assert "MSG_TOO_MANY_FIELDS" in codes(d)


def test_enum_rules():
    e = Enum("MODE", "m", False, [EnumEntry("MODE_A", 0), EnumEntry("OTHER", 0), EnumEntry("MODE_BIG", 300)])
    d = Dialect("x", enums=[e], messages=[Message(43001, "M", "d", [
        Field("mode", "uint8_t", enum="MODE"), Field("f", "float", enum="MODE"), Field("g", "uint8_t", enum="NOPE"),
    ])])
    c = codes(d)
    assert {"ENTRY_PREFIX", "ENTRY_DUPLICATE_VALUE", "ENUM_OVERFLOW", "ENUM_FIELD_TYPE", "ENUM_MISSING"} <= c


def test_bitmask_rule():
    e = Enum("FLAGS", "f", True, [EnumEntry("FLAGS_A", 1), EnumEntry("FLAGS_B", 3)])
    assert "BITMASK_NOT_POW2" in codes(Dialect("x", enums=[e]))


def test_enum_from_include_resolves(registry):
    d = Dialect("x", includes=["common.xml"], messages=[Message(43001, "M", "d", [Field("t", "uint8_t", enum="MAV_TYPE")])])
    assert "ENUM_MISSING" not in codes(d, registry)


def test_suggest_ids_avoid_upstream(registry):
    used = set(registry.messages_by_id())
    for i in suggest_ids(Dialect("x"), registry, start=42000, count=10):
        assert all(abs(i - u) > 50 for u in used)
