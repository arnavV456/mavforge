import copy

from mavforge.diff import diff, verdict
from mavforge.merge import merge
from mavforge.model import Dialect, Enum, EnumEntry, Field, Message


def kinds(changes):
    return {c.kind for c in changes}


def test_identical(example):
    assert verdict(diff(example, copy.deepcopy(example))) == "identical"


def test_extension_is_compatible(example):
    new = copy.deepcopy(example)
    new.messages[0].fields.append(Field("extra", "float", extension=True))
    ch = diff(example, new)
    assert verdict(ch) == "compatible" and "extension_added" in kinds(ch)


def test_type_change_is_breaking(example):
    new = copy.deepcopy(example)
    new.messages[0].fields[1].type = "double"
    ch = diff(example, new)
    assert verdict(ch) == "breaking" and {"field_type_changed", "crc_extra_changed"} <= kinds(ch)


def test_reorder_same_size_is_breaking_and_cross_size_is_source(example):
    new = copy.deepcopy(example)
    f = new.messages[0].fields
    f[1], f[2] = f[2], f[1]  # two floats: changes wire order
    assert "wire_order_changed" in kinds(diff(example, new))
    new = copy.deepcopy(example)
    f = new.messages[0].fields
    f[0], f[1] = f[1], f[0]  # uint8 and float: wire order unchanged
    ch = diff(example, new)
    assert verdict(ch) == "source" and "argument_order_changed" in kinds(ch)


def test_enum_value_change(example):
    new = copy.deepcopy(example)
    new.enums[0].entries[1].value = 5
    assert "enum_value_changed" in kinds(diff(example, new))


def test_docs_only(example):
    new = copy.deepcopy(example)
    new.messages[0].description = "changed"
    assert verdict(diff(example, new)) == "docs"


def test_merge_conflicts():
    a = Dialect("a", enums=[Enum("E", "", False, [EnumEntry("E_X", 1)])],
                messages=[Message(43000, "A_MSG", "", [Field("x", "uint8_t")])])
    b = Dialect("b", enums=[Enum("E", "", False, [EnumEntry("E_Y", 1), EnumEntry("E_Z", 2)])],
                messages=[Message(43000, "B_MSG", "", [Field("x", "uint8_t")]),
                          Message(43001, "A_MSG", "", [Field("x", "uint8_t")]),
                          Message(43002, "OK_MSG", "", [Field("x", "uint8_t", enum="NOPE")])])
    merged, conflicts = merge([a, b])
    k = {c.kind for c in conflicts}
    assert {"duplicate_id", "duplicate_name", "enum_value_clash", "missing_enum"} <= k
    assert [m.name for m in merged.messages] == ["A_MSG", "OK_MSG"]
    assert [e.name for e in merged.enums[0].entries] == ["E_X", "E_Z"]


def test_merge_with_includes(registry, example):
    merged, conflicts = merge([example], registry=registry, expand_includes=True)
    assert not conflicts
    assert merged.message_by_name("HEARTBEAT") and merged.message_by_name("DRONE_HEALTH")
