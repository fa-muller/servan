"""The template ships inside the package."""
import importlib.resources

from servan.scaffold import PackagedTemplateSource

RESOURCE = importlib.resources.files("servan").joinpath("template")


def test_template_is_a_package_resource():
    assert RESOURCE.is_dir()
    for rel in ("AGENTS.md", ".servan.toml", ".githooks", ".opencode", "wiki", "tools"):
        assert RESOURCE.joinpath(rel).exists(), f"missing packaged template entry: {rel}"


def test_read_files_returns_every_packaged_file():
    files = PackagedTemplateSource().read_files()
    with importlib.resources.as_file(RESOURCE) as root:
        assert set(files) == {p.relative_to(root).as_posix()
                              for p in root.rglob("*") if p.is_file()}
    assert files["AGENTS.md"] == RESOURCE.joinpath("AGENTS.md").read_bytes()


def test_shipped_scripts_have_unix_line_endings():
    files = PackagedTemplateSource().read_files()
    for rel in (".githooks/pre-commit", "tools/wiki-status.sh"):
        assert b"\r" not in files[rel], rel
