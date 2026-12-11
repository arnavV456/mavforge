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


def _at(i, registry, name="x"):
    d = Dialect(name, includes=["common.xml"], messages=[Message(i, "MY_MSG", "d", [Field("a", "uint8_t")])])
    return {x.code: x for x in validate(d, registry)}


def test_id_inside_vendor_block_warns(registry):
    diags = _at(11990, registry)  # ardupilotmega.xml block, unused id
    assert diags["ID_ALLOCATED"].severity == "warning"
    assert "ardupilotmega.xml" in diags["ID_ALLOCATED"].message


def test_own_block_is_fine(registry):
    assert "ID_ALLOCATED" not in _at(60040, registry, name="storm32")


def test_reserved_next_and_future_blocks(registry):
    assert "mavlink-military" in _at(53500, registry)["ID_RESERVED"].message
    assert _at(52615, registry)["ID_NEXT_BLOCK"].severity == "warning"
    assert _at(55555, registry)["ID_FUTURE_BLOCK"].severity == "info"
    assert not {k for k in _at(43100, registry) if k.startswith("ID_")}


def test_mav_cmd_extension_checked_against_command_blocks(registry):
    cmd = Enum("MAV_CMD", "", entries=[EnumEntry("MAV_CMD_MY_THING", 42500, "")])
    d = Dialect("x", includes=["common.xml"], enums=[cmd])
    diags = {x.code: x for x in validate(d, registry)}
    assert "ardupilotmega.xml" in diags["ID_ALLOCATED"].message and "command" in diags["ID_ALLOCATED"].message


def test_suggest_ids_skip_allocated_blocks(registry):
    blocks = [r for r in registry.id_ranges if r.what == "messages"]
    assert blocks, "all.xml range comments should parse"
    for i in suggest_ids(Dialect("x"), registry, start=52000, count=20):
        assert not any(r.contains(i) for r in blocks)


def test_parse_range_comment():
    from mavforge.id_ranges import parse_comment
    rs = parse_comment("""Reserved range of IDs: https://github.com/dronecode/mavlink-military
    contact: @someone on GitHub
    messages: 53000 - 53999
    commands: ? - ?""")
    assert len(rs) == 1 and rs[0].kind == "reserved" and (rs[0].low, rs[0].high) == (53000, 53999)
    assert "mavlink-military" in rs[0].owner and "@someone" in rs[0].note


def _advice(fields, registry=None, **kw):
    d = Dialect("x", includes=["common.xml"] if registry else [],
                messages=[Message(43001, "MY_MSG", "d", fields)])
    return {x.code: x for x in validate(d, registry) if x.code.startswith("ADVISE_")}


def test_advise_single_value():
    a = _advice([Field("time_boot_ms", "uint32_t", units="ms"), Field("rpm", "float")])
    assert set(a) == {"ADVISE_NAMED_VALUE"} and "NAMED_VALUE_FLOAT" in a["ADVISE_NAMED_VALUE"].message
    a = _advice([Field("count", "int32_t")])
    assert "NAMED_VALUE_INT" in a["ADVISE_NAMED_VALUE"].message


def test_advise_small_vectors_and_arrays():
    assert set(_advice([Field("ax", "float"), Field("ay", "float")])) == {"ADVISE_DEBUG_VECT"}
    assert set(_advice([Field("v", "float[12]")])) == {"ADVISE_DEBUG_FLOAT_ARRAY"}
    assert set(_advice([Field("len", "uint8_t"), Field("data", "uint8_t[100]")])) == {"ADVISE_TUNNEL"}
    assert set(_advice([Field("msg", "char[40]")])) == {"ADVISE_STATUSTEXT"}


def test_no_advice_for_rich_messages(example, registry):
    assert not [x for x in validate(example, registry) if x.code.startswith("ADVISE_")]
    # enums and doubles mean a custom message is justified
    assert not _advice([Field("a", "double"), Field("b", "double")])
    assert not _advice([Field("mode", "uint8_t", enum="HEALTH_STATE")])


def test_advise_similar_upstream(registry):
    a = _advice([Field("voltages", "uint16_t[10]"), Field("current_battery", "int16_t"),
                 Field("battery_remaining", "int8_t"), Field("temperature", "int16_t")], registry)
    assert "BATTERY_STATUS" in a["ADVISE_SIMILAR_UPSTREAM"].message


def test_text_rules_do_not_flag_any_upstream_dialect(registry):
    for d in registry.all_dialects:
        hits = [x.code for x in validate(d, None) if x.code.startswith("TEXT_")]
        assert not hits, (d.name, hits)


def test_text_rules():
    from mavforge.model import EnumEntry
    bad = Dialect("x", messages=[Message(43001, "M", "ends a */ comment", [Field("a", "uint8_t", "back\\\\slash", units='"q"')])],
                  enums=[Enum("E", 'says "hi"', entries=[EnumEntry("E_A", 0, "uses ${var}")])])
    got = {x.code for x in validate(bad)}
    assert {"TEXT_COMMENT_END", "TEXT_BACKSLASH", "TEXT_QUOTE", "TEXT_TEMPLATE_SYNTAX"} <= got
    assert "DIALECT_EMPTY" in codes(Dialect("empty"))


def test_upstream_dialects_validate_without_errors_or_allocation_warnings(registry):
    """Upstream's own files are the reference: validating one must not fail or claim its
    commands sit in someone else's block (development.xml stages common.xml's commands,
    and ArduPilot's legacy commands predate the block allocations)."""
    for name in registry.names():
        if name in ("all.xml", "test.xml", "python_array_test.xml"):
            continue
        ds = validate(registry.load(name), registry)
        assert not [x for x in ds if x.severity == "error"], (name, [x.message for x in ds if x.severity == "error"])
        assert not [x for x in ds if x.code.startswith("ID_")], name


def test_bitmask_wider_than_field_is_a_warning(registry):
    from mavforge.model import Dialect, Enum, EnumEntry, Field, Message
    flags = Enum("MY_FLAGS", bitmask=True, entries=[EnumEntry("MY_FLAGS_A", 1), EnumEntry("MY_FLAGS_HIGH", 65536)])
    plain = Enum("MY_MODE", entries=[EnumEntry("MY_MODE_A", 1), EnumEntry("MY_MODE_HIGH", 65536)])
    d = Dialect(name="t", includes=["common.xml"], enums=[flags, plain], messages=[Message(
        id=43500, name="MY_MSG", fields=[Field("flags", "uint16_t", enum="MY_FLAGS"),
                                         Field("mode", "uint16_t", enum="MY_MODE")])])
    ds = [x for x in validate(d, registry) if x.code == "ENUM_OVERFLOW"]
    by_field = {x.message.split(":")[0]: x for x in ds}
    assert by_field["MY_MSG.flags"].severity == "warning" and "MY_FLAGS_HIGH" in by_field["MY_MSG.flags"].message
    assert by_field["MY_MSG.mode"].severity == "error"
