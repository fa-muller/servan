"""The template as the package serves it."""
from servan.scaffold import PackagedTemplateSource

NEEDED = (".gitattributes", ".githooks/pre-commit", ".gitignore", ".opencode/agent/engineer.md",
          ".servan.toml", "AGENTS.md", "specs/.gitkeep", "tools/wiki-status.sh", "wiki/index.md")


def test_template_source_serves_dotfiles_and_nested_files_by_posix_path():
    files = PackagedTemplateSource().read_files()
    assert [rel for rel in NEEDED if rel not in files] == []


def test_shipped_scripts_have_unix_line_endings():
    files = PackagedTemplateSource().read_files()
    for rel in (".githooks/pre-commit", "tools/wiki-status.sh"):
        assert b"\r" not in files[rel], rel
