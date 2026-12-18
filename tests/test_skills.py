"""Installing library skills."""
import hashlib
import json
import pathlib

import pytest
from fakes import FixedClock
from typer.testing import CliRunner

from servan.cli.app import app
from servan.config import ConfigError
from servan.library import LibraryLoader, LibraryService
from servan.library.lockfile import folder_hash
from servan.rendering import SyncService

SKILL_MD = "---\nname: react-quality\ndescription: React review checklist\n---\n# React\n"
LINT_SH = "#!/bin/sh\nnpx biome check .\n"
LOGO = b"\x89PNG\r\n\x1a\n\x00fake"


@pytest.fixture
def library_dir(tmp_path, monkeypatch):
    d = tmp_path / "library"
    (d / "agents").mkdir(parents=True)
    (d / "agents" / "math-sme.md").write_text(
        "---\ndescription: m\nmode: subagent\nmodel: ollama/x\n---\nbody\n")
    skill = d / "skills" / "react-quality"
    (skill / "scripts").mkdir(parents=True)
    (skill / "SKILL.md").write_text(SKILL_MD)
    (skill / "scripts" / "lint.sh").write_text(LINT_SH)
    (skill / "logo.png").write_bytes(LOGO)
    monkeypatch.setenv("SERVAN_LIBRARY_DIR", str(d))
    return d


@pytest.fixture
def skill_project(tmp_path):
    root = tmp_path / "proj"
    (root / ".opencode").mkdir(parents=True)
    (root / ".servan.toml").write_text(
        'profile = "test"\n\n[team]\nskills = ["react-quality"]\n')
    return root


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


def read_lock(root):
    return json.loads((root / ".servan/library.lock.json").read_text())


def test_skill_installs_byte_identical_no_injection(cfg_dir, library_dir, skill_project):
    SyncService(clock=FixedClock()).sync(skill_project)
    assert tree(skill_project / ".opencode/skills/react-quality") == \
        tree(library_dir / "skills/react-quality")
    entry = read_lock(skill_project)["installs"]["skill:react-quality"]
    assert entry["kind"] == "skill" and entry["date"] == "2026-08-07"
    assert entry["source"] == "skills/react-quality" and entry["sha256"]


def test_skill_local_edits_preserved_unless_force(cfg_dir, library_dir, skill_project):
    SyncService(clock=FixedClock()).sync(skill_project)
    installed = skill_project / ".opencode/skills/react-quality/SKILL.md"
    installed.write_text("my local rewrite\n")
    SyncService(clock=FixedClock()).sync(skill_project)
    assert installed.read_text() == "my local rewrite\n"
    SyncService(clock=FixedClock()).sync(skill_project, force=True)
    assert installed.read_text() == SKILL_MD


def test_library_skill_update_propagates_when_untouched(cfg_dir, library_dir, skill_project):
    SyncService(clock=FixedClock()).sync(skill_project)
    (library_dir / "skills/react-quality/SKILL.md").write_text(SKILL_MD + "v2\n")
    (library_dir / "skills/react-quality/scripts/lint.sh").unlink()
    (library_dir / "skills/react-quality/refs.md").write_text("refs\n")
    SyncService(clock=FixedClock()).sync(skill_project)
    assert tree(skill_project / ".opencode/skills/react-quality") == \
        tree(library_dir / "skills/react-quality")


def test_other_line_endings_after_a_checkout_are_not_a_local_edit(cfg_dir, library_dir,
                                                                  skill_project):
    SyncService(clock=FixedClock()).sync(skill_project)
    installed = skill_project / ".opencode/skills/react-quality"
    for name in ("SKILL.md", "scripts/lint.sh"):
        unix = (installed / name).read_bytes().replace(b"\r\n", b"\n")
        (library_dir / "skills/react-quality" / name).write_bytes(unix)
        (installed / name).write_bytes(unix.replace(b"\n", b"\r\n"))
    results = SyncService(clock=FixedClock()).sync(skill_project)
    assert [r.summary for r in results if "skill" in r.summary] == [
        "library skill react-quality up to date"]
    (library_dir / "skills/react-quality/SKILL.md").write_text(SKILL_MD + "v2\n")
    SyncService(clock=FixedClock()).sync(skill_project)
    assert (installed / "SKILL.md").read_text() == SKILL_MD + "v2\n"


def test_a_changed_binary_file_is_still_a_local_edit(cfg_dir, library_dir, skill_project):
    SyncService(clock=FixedClock()).sync(skill_project)
    logo = skill_project / ".opencode/skills/react-quality/logo.png"
    logo.write_bytes(LOGO.replace(b"\r\n", b"\n"))
    results = SyncService(clock=FixedClock()).sync(skill_project)
    assert any("kept (edited locally)" in r.summary for r in results)


def test_folder_hash_does_not_depend_on_the_platform(tmp_path):
    files = {"SKILL.md": b"a\n", "refs.md": b"b\n", "scripts/lint.sh": b"c\n"}
    expected = hashlib.sha256()
    for rel, content in files.items():
        (tmp_path / rel).parent.mkdir(exist_ok=True)
        (tmp_path / rel).write_bytes(content)
        expected.update(rel.encode() + b"\0" + content + b"\0")
    assert folder_hash(tmp_path) == expected.hexdigest()


def test_check_mode_reports_skill_drift_without_writing(cfg_dir, library_dir, skill_project):
    SyncService(clock=FixedClock()).sync(skill_project)
    (library_dir / "skills/react-quality/SKILL.md").write_text(SKILL_MD + "v2\n")
    results = SyncService(clock=FixedClock()).sync(skill_project, check=True)
    drift = [r for r in results if "react-quality" in r.path.name and r.changed]
    assert len(drift) == 1
    assert (skill_project / ".opencode/skills/react-quality/SKILL.md").read_text() == SKILL_MD


def test_add_routes_agents_and_skills(library_dir, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / ".servan.toml").write_text('profile = "test"\n')
    service = LibraryService(LibraryLoader(library_dir))
    service.add(root, "react-quality")
    service.add(root, "math-sme")
    text = (root / ".servan.toml").read_text()
    assert 'skills = ["react-quality"]' in text
    assert 'extra_agents = ["math-sme"]' in text
    with pytest.raises(ConfigError, match="unknown library item 'nope'"):
        service.add(root, "nope")


def test_remove_skill_deletes_unmodified_install(cfg_dir, library_dir, skill_project):
    SyncService(clock=FixedClock()).sync(skill_project)
    LibraryService(LibraryLoader(library_dir)).remove(skill_project, "react-quality")
    assert not (skill_project / ".opencode/skills/react-quality").exists()
    assert 'skills = []' in (skill_project / ".servan.toml").read_text()
    assert "skill:react-quality" not in read_lock(skill_project)["installs"]


def test_import_claude_copies_folder_unchanged(library_dir, tmp_path):
    source = tmp_path / "downloads" / "pdf-tools"
    (source / "refs").mkdir(parents=True)
    (source / "SKILL.md").write_text("---\nname: pdf-tools\ndescription: x\n---\n")
    (source / "refs" / "spec.pdf").write_bytes(b"%PDF-fake")
    target = LibraryService(LibraryLoader(library_dir)).import_claude(source)
    assert target == library_dir / "skills" / "pdf-tools"
    assert tree(target) == tree(source)
    with pytest.raises(ConfigError, match="already exists"):
        LibraryService(LibraryLoader(library_dir)).import_claude(source)
    with pytest.raises(ConfigError, match=r"no SKILL\.md"):
        LibraryService(LibraryLoader(library_dir)).import_claude(tmp_path / "downloads")


def test_import_claude_from_inside_the_skill_folder(library_dir, tmp_path, monkeypatch):
    source = tmp_path / "downloads" / "pdf-tools"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text("---\nname: pdf-tools\ndescription: x\n---\n")
    monkeypatch.chdir(source)
    target = LibraryService(LibraryLoader(library_dir)).import_claude(pathlib.Path("."))
    assert target == library_dir / "skills" / "pdf-tools"
    assert list(LibraryLoader(library_dir).skills()) == ["pdf-tools", "react-quality"]


def test_new_skill_scaffolds_and_refuses_overwrite(library_dir):
    service = LibraryService(LibraryLoader(library_dir))
    created = service.new_skill("data-quality")
    assert created == library_dir / "skills" / "data-quality" / "SKILL.md"
    assert "name: data-quality" in created.read_text()
    with pytest.raises(ConfigError, match="already exists"):
        service.new_skill("data-quality")


def test_cli_list_shows_skill_state(cfg_dir, library_dir, skill_project):
    result = CliRunner().invoke(app, ["library", "list", "-p", str(skill_project)])
    assert result.exit_code == 0
    assert "react-quality (installed)" in result.output
    assert "math-sme (available)" in result.output
