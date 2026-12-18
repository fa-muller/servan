"""Template, examples and README stay usable."""
import importlib.resources
import pathlib
import re
import shutil
import tomllib

import pytest
import typer.main

from servan.cli import app
from servan.config import ConfigLoader, ProjectConfig, StandardsLoader
from servan.config.provider import Zone
from servan.governance import AccessPolicy
from servan.infrastructure import SubprocessRunner
from servan.library import LibraryLoader
from servan.run import ConfidentialData
from servan.team import TeamResolver

TEMPLATE = importlib.resources.files("servan").joinpath("template")
REPO = pathlib.Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"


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
    loader = LibraryLoader(EXAMPLES / "library")
    assert "math-sme" in loader.agents()
    assert "react-quality" in loader.skills()
    source = loader.agent_source("math-sme")
    assert "\nmodel:" in source
    assert "name: react-quality" in loader.skills()["react-quality"].read_text()


def test_example_config_resolves_every_shipped_role():
    config = ConfigLoader(EXAMPLES / "config").load_global()
    roles = {path.name.removesuffix(".md")
             for path in TEMPLATE.joinpath(".opencode/agent").iterdir()}
    for profile in config.profiles:
        team = TeamResolver(config).resolve(ProjectConfig(profile=profile))
        assert roles <= team.keys(), profile


def test_customer_example_clears_only_the_local_model():
    example = EXAMPLES / "customer-data"
    project = ProjectConfig.model_validate(
        tomllib.loads((example / "project/.servan.toml").read_text(encoding="utf-8")))
    config = ConfigLoader(example / "config").load_global()
    team = TeamResolver(config).resolve(project)
    policy = AccessPolicy(project, team)
    assert {"architect", *config.council.voters} <= team.keys()
    assert [role for role in team if policy.cleared(role)] == ["data-engineer"]
    assert [role for role in team if team[role].provider.zone is Zone.LOCAL] == ["data-engineer"]


def test_customer_example_has_no_customer_in_its_public_files(tmp_path):
    """Otherwise `servan run` would stop at the first task of the README's walk-through."""
    root = tmp_path / "project"
    shutil.copytree(EXAMPLES / "customer-data/project", root)
    (root / "data").mkdir()
    (root / "customers.sample.csv").rename(root / "data/customers.csv")
    project = ProjectConfig.model_validate(
        tomllib.loads((root / ".servan.toml").read_text(encoding="utf-8")))
    config = ConfigLoader(EXAMPLES / "customer-data/config").load_global()
    policy = AccessPolicy(project, TeamResolver(config).resolve(project))
    data = ConfidentialData(root, policy, SubprocessRunner())
    assert data.files == ("data/customers.csv",) and data.exposed() == ()


def test_readme_lists_every_command():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    for command in typer.main.get_command(app).commands:
        assert f"`servan {command}" in readme, command


@pytest.mark.parametrize("page", ["README.md", "CLAUDE.md"])
def test_links_between_documents_resolve(page):
    path = REPO / page
    targets = re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", path.read_text(encoding="utf-8"))
    missing = [target for target in targets
               if "://" not in target and not (path.parent / target).exists()]
    assert missing == []
