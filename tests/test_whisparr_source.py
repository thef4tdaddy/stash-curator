"""The companion source must preserve Curator and exclude user configuration."""

import hashlib
import importlib.util
import subprocess
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "add_whisparr_source.py"
spec = importlib.util.spec_from_file_location("whisparr_source", SCRIPT)
assert spec and spec.loader
source = importlib.util.module_from_spec(spec)
spec.loader.exec_module(source)


def test_package_preserves_all_curator_entries_and_configuration(tmp_path):
    plugin = tmp_path / "checkout" / "plugins" / "whisparr-sync"
    plugin.mkdir(parents=True)
    for name in (*source.FILES, "config.toml"):
        (plugin / name).write_text(name)
    (plugin / "whisparr-sync.yml").write_text("name: Whisparr Sync\nversion: 1.5\n")
    (plugin / "new_module.py").write_text("new companion module")
    checkout = tmp_path / "checkout"
    subprocess.run(["git", "init", "-b", "main", str(checkout)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(checkout), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(checkout), "-c", "user.name=Package Test",
         "-c", "user.email=test@example.test", "-c", "commit.gpgsign=false", "commit", "-m", "Plugin fixture"],
        check=True,
        capture_output=True,
    )
    revision = subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip()
    (plugin / "state").mkdir()
    (plugin / "state" / "private.json").write_text("private checkpoint")
    output = tmp_path / "preview"
    output.mkdir()
    original = (
        "- id: stash-curator\n  version: existing\n"
        "  path: https://example.test/curator.zip\n  sha256: unchanged\n"
    )
    for name in ("index.yml", "index-linux-amd64.yml"):
        (output / name).write_text(original)
    archive = source.build(tmp_path / "checkout", output, "thef4tdaddy/stash-curator")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    for index in output.glob("index*.yml"):
        text = index.read_text()
        assert text.startswith(original)
        assert text.count("- id: stash-curator\n") == 1
        assert text.count("- id: whisparr-sync\n") == 1
        assert f"  version: 1.5-{revision[:7]}\n" in text
        assert f"  sha256: {digest}\n" in text
        assert f"/stashui-preview/{archive.name}\n" in text
    with zipfile.ZipFile(archive) as package:
        assert package.testzip() is None
        assert package.read("duplicate_import.py") == b"duplicate_import.py"
        assert package.read("new_module.py") == b"new companion module"
        assert set(package.namelist()) == {*source.FILES, "new_module.py", "config.example.toml", "INSTALL.md"}
    # Running the companion publisher again neither duplicates entries nor changes bytes.
    source.build(tmp_path / "checkout", output, "thef4tdaddy/stash-curator")
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == digest
    assert (output / "index.yml").read_text().count("- id: whisparr-sync\n") == 1


def test_refuse_source_without_curator():
    with pytest.raises(ValueError, match="existing Stash Curator"):
        source.extend_source("- id: unrelated\n", "new entry\n")


def test_workflows_use_the_same_plugin_branch_and_publish_serially():
    root = Path(__file__).parents[1]
    for workflow in ("stashui-preview.yml", "whisparr-source.yml"):
        text = (root / ".github" / "workflows" / workflow).read_text()
        assert "repository: thef4tdaddy/whisparr-sync\n          ref: main" in text
        assert "group: stashui-preview" in text
