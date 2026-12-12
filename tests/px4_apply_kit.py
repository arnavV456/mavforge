"""Apply a MAVForge PX4 kit to a PX4 checkout, following the kit's README step by step.

Used to prepare the tree for tests/test_px4_sitl.py:

    mavforge px4 tests/fixtures/mf_test.xml -o /tmp/px4_kit
    python tests/px4_apply_kit.py /tmp/px4_kit $PX4_DIR
    make -C $PX4_DIR px4_sitl_default

It edits the tree in place (dialect, msg/, streams, receiver, SITL board config), so
use a checkout you keep for testing. Running it twice changes nothing the second time.
Written against PX4 v1.17 (main, 2026); the anchors it inserts next to are checked.
"""

import re
import shutil
import sys
from pathlib import Path


def _insert(text: str, anchor: str, new: str, where: str = "before") -> str:
    if new in text:
        return text
    if anchor not in text:
        sys.exit(f"anchor not found, PX4 layout changed: {anchor!r}")
    return text.replace(anchor, new + anchor if where == "before" else anchor + new, 1)


def apply(kit: Path, px4: Path) -> str:
    xml = next(kit.glob("*.xml"))
    dialect = xml.stem
    mav = px4 / "src/modules/mavlink"

    # 1. dialect, selected for the SITL board
    shutil.copy(xml, mav / "mavlink/message_definitions/v1.0" / xml.name)
    board = px4 / "boards/px4/sitl/default.px4board"
    b = board.read_text()
    line = f'CONFIG_MAVLINK_DIALECT="{dialect}"'
    b = re.sub(r'CONFIG_MAVLINK_DIALECT="[^"]*"', line, b) if "CONFIG_MAVLINK_DIALECT" in b else b + line + "\n"
    board.write_text(b)

    # 2. uORB topics
    cm = px4 / "msg/CMakeLists.txt"
    c = cm.read_text()
    for f in sorted((kit / "msg").glob("*.msg")):
        shutil.copy(f, px4 / "msg" / f.name)
        c = _insert(c, "set(msg_files\n", f"\t{f.name}\n", "after")
    cm.write_text(c)

    # 3. streams (vehicle -> GCS)
    mm = mav / "mavlink_messages.cpp"
    m = mm.read_text()
    for f in sorted((kit / "streams").glob("*.hpp")):
        shutil.copy(f, mav / "streams" / f.name)
        cls = re.search(r"class (\w+) : public MavlinkStream", f.read_text()).group(1)
        m = _insert(m, "#if !defined(CONSTRAINED_FLASH)\n# include \"streams/ADSB_VEHICLE.hpp\"",
                    f'#include "streams/{f.stem}.hpp"\n')
        m = _insert(m, "#if defined(DEBUG_VECT_HPP)\n",
                    f"#if defined({f.stem}_HPP)\n\tcreate_stream_list_item<{cls}>(),\n#endif\n")
    mm.write_text(m)

    # 4. receiver (GCS -> vehicle), from the kit's snippets
    rh, rc = mav / "mavlink_receiver.h", mav / "mavlink_receiver.cpp"
    h, cpp = rh.read_text(), rc.read_text()
    for f in sorted((kit / "receiver").glob("*.snippet.cpp")):
        t = f.read_text()
        hdr = t.split("// ---- mavlink_receiver.h ----\n")[1].split("// ---- mavlink_receiver.cpp, in")[0]
        case = t.split("switch ----\n")[1].split("// ---- mavlink_receiver.cpp ----\n")[0].strip()
        body = t.split("// ---- mavlink_receiver.cpp ----\n")[1]
        lines = [x for x in hdr.splitlines() if x.strip() and not x.startswith("//")]
        include = next(x for x in lines if x.startswith("#include"))
        decl, pub = [x for x in lines if not x.startswith("#include")]
        h = _insert(h, "#include <uORB/topics/airspeed.h>", include + "\n")
        h = _insert(h, "\tvoid handle_message_debug_vect(mavlink_message_t *msg);", "\t" + decl + "\n")
        h = _insert(h, "\tuORB::Publication<debug_vect_s>", "\t" + pub + "\n")
        cpp = _insert(cpp, "\tcase MAVLINK_MSG_ID_DEBUG_VECT:\n", "\t" + case.replace("\n", "\n\t") + "\n\n")
        if body.strip() not in cpp:
            cpp += "\n" + body
    rh.write_text(h)
    rc.write_text(cpp)
    return dialect


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: px4_apply_kit.py KIT_DIR PX4_DIR")
    print("applied", apply(Path(sys.argv[1]), Path(sys.argv[2])))
