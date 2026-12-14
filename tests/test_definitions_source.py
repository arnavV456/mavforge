"""fetch-definitions records which upstream commit it used, and can pin one."""

import io
import json
import tarfile

import pytest

from mavforge import registry
from mavforge.registry import SOURCE_FILE, definitions_source, describe_source, fetch_definitions

SHA = "0123456789abcdef0123456789abcdef01234567"


def _tarball(files: dict[str, bytes], commit: str | None = SHA) -> bytes:
    buf = io.BytesIO()
    pax = {"comment": commit} if commit else {}
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.PAX_FORMAT, pax_headers=pax) as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(f"mavlink-x/message_definitions/v1.0/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture
def served(monkeypatch):
    """Serve a fake GitHub archive and remember which URL was asked for."""
    seen = {}
    archives = {}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(url, timeout=None, context=None):
        seen["url"] = url
        return Resp(archives["data"])

    monkeypatch.setattr(registry.urllib.request, "urlopen", urlopen)

    def git(*a, **k):
        raise AssertionError("git fallback should not run")

    monkeypatch.setattr(registry, "_download_git", git)
    return seen, archives


def test_records_ref_and_commit(tmp_path, served):
    seen, archives = served
    archives["data"] = _tarball({"common.xml": b"<mavlink/>", "minimal.xml": b"<mavlink/>"})
    fetch_definitions(tmp_path, ref="v1.0.12")
    assert seen["url"].endswith("/mavlink/mavlink/tar.gz/v1.0.12")
    src = definitions_source(tmp_path)
    assert src["ref"] == "v1.0.12" and src["commit"] == SHA and src["repository"] == "mavlink/mavlink"
    assert describe_source(src) == f"upstream definitions: mavlink/mavlink v1.0.12 @ {SHA[:12]}"


def test_refetch_drops_files_the_new_ref_lacks(tmp_path, served):
    _, archives = served
    archives["data"] = _tarball({"common.xml": b"<mavlink/>", "old.xml": b"<mavlink/>"})
    fetch_definitions(tmp_path)
    archives["data"] = _tarball({"common.xml": b"<mavlink/>"})
    fetch_definitions(tmp_path, ref=SHA)
    assert sorted(p.name for p in tmp_path.glob("*.xml")) == ["common.xml"]
    assert definitions_source(tmp_path)["ref"] == SHA


def test_keeps_unrelated_files_in_a_folder_it_did_not_fill(tmp_path, served):
    _, archives = served
    (tmp_path / "mine.xml").write_text("<mavlink/>")
    archives["data"] = _tarball({"common.xml": b"<mavlink/>"})
    fetch_definitions(tmp_path)
    assert (tmp_path / "mine.xml").exists()


def test_bad_commit_comment_is_not_recorded(tmp_path, served):
    _, archives = served
    archives["data"] = _tarball({"common.xml": b"<mavlink/>"}, commit="not a sha")
    fetch_definitions(tmp_path)
    assert definitions_source(tmp_path)["commit"] is None
    assert "unknown commit" in describe_source(definitions_source(tmp_path))


@pytest.mark.parametrize("ref", ["", "--upload-pack=x", "../x", "a b", "/etc", "x;y"])
def test_rejects_unsafe_refs(tmp_path, ref):
    with pytest.raises(ValueError):
        fetch_definitions(tmp_path, ref=ref)


def test_unrecorded_folder(tmp_path):
    assert definitions_source(tmp_path) is None
    (tmp_path / SOURCE_FILE).write_text("[1, 2]")
    assert definitions_source(tmp_path) is None
    assert describe_source(None) == "upstream definitions: source not recorded"


def test_check_reports_source_in_sarif(tmp_path, served):
    from mavforge import check
    from mavforge.registry import Registry

    _, archives = served
    defs = tmp_path / "defs"
    archives["data"] = _tarball({"common.xml": b'<?xml version="1.0"?><mavlink><messages/></mavlink>'})
    fetch_definitions(defs, ref=SHA)
    d = tmp_path / "mine.xml"
    d.write_text('<?xml version="1.0"?><mavlink><dialect>0</dialect><messages>'
                 '<message id="42000" name="MY_MSG"><description>x</description>'
                 '<field type="uint8_t" name="a">a</field></message></messages></mavlink>')
    text, _, _ = check.run([str(d)], Registry(defs), fmt="sarif")
    props = json.loads(text)["runs"][0]["properties"]["upstreamDefinitions"]
    assert props["commit"] == SHA
