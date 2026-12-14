import shutil

import pytest
from jsonschema import ValidationError

from core.target_loader import TARGETS, list_targets, load_target, read_doc


def test_mixed(tmp_path):
    shutil.copytree(TARGETS / "_schema", tmp_path / "_schema")
    pack = tmp_path / "mixed"
    shutil.copytree(TARGETS / "ame_current", pack)
    manifest = pack / "isa_manifest.yaml"
    manifest.write_text(manifest.read_text().replace("xame-gem5]", "xame-gem5, RVV]"))
    assert list_targets(tmp_path) == ["mixed"]
    assert "RVV" in load_target("mixed", tmp_path)["isa_manifest"]["extensions"]
    assert read_doc("mixed", "ame_isa", tmp_path)
    with manifest.open("a") as f:
        f.write("unexpected: true\n")
    with pytest.raises(ValidationError):
        load_target("mixed", tmp_path)
