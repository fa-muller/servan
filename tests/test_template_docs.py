"""Template, examples and README stay usable."""
import importlib.resources
import pathlib
import tomllib

from servan.config import ProjectConfig, StandardsLoader
from servan.library import LibraryLoader

TEMPLATE = importlib.resources.files("servan").joinpath("template")
EXAMPLES = pathlib.Path(__file__).resolve().parents[1] / "examples"


def test_template_agents_md_references_standards_and_skills():
    text = TEMPLATE.joinpath("AGENTS.md").read_text(encoding="utf-8")
    assert "STANDARDS.md" in text
    assert ".opencode/skills" in text
    assert ".claude/skills" in text


def test_template_servan_toml_validates_with_commented_examples():
    raw = TEMPLATE.joinpath(".servan.toml").read_bytes()
    text = raw.decode()
    assert "# standards = [" in text
    assert "# [team]" in text and "# extra_agents" in text and "# skills" in text
    config = ProjectConfig.model_validate(tomllib.loads(text))
    assert config.standards == () and config.team.extra_agents == ()


def test_examples_standards_all_load():
    loader = StandardsLoader(EXAMPLES / "standards")
    assert loader.available() == ["base", "python", "react-typescript"]
    for name in loader.available():
        merged = loader.load(name)
        assert merged.sections, name


def test_examples_library_seeds_are_valid():
    loader = LibraryLoader(EXAMPLES)
    assert "math-sme" in loader.agents()
    assert "react-quality" in loader.skills()
    source = loader.agent_source("math-sme")
    assert "\nmodel:" in source
    assert "name: react-quality" in loader.skills()["react-quality"].read_text()


def test_readme_documents_v05_commands_and_walkthroughs():
    readme = (pathlib.Path(__file__).resolve().parents[1] / "README.md").read_text()
    for command in ("servan init", "servan survey", "servan standards",
                    "servan check", "servan library"):
        assert command in readme, command
    assert "--dry-run" in readme
    assert "@product" in readme
    assert ".claude/skills" in readme
    assert "## How it works" in readme
    assert "## Where you interact" in readme
    assert "## Scenarios" in readme and "@surveyor" in readme
    assert "git config --unset core.hooksPath" in readme
