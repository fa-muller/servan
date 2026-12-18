"""Where OpenCode looks for agents and skills inside a project."""
from __future__ import annotations

import pathlib

# OpenCode loads agents from both folders, so a project may use either or both.
AGENT_DIRS = (".opencode/agent", ".opencode/agents")
SKILLS_DIR = ".opencode/skills"


def agent_files(root: pathlib.Path, name: str) -> list[pathlib.Path]:
    """The agent's file in every folder that has one."""
    paths = [root / folder / f"{name}.md" for folder in AGENT_DIRS]
    return [path for path in paths if path.is_file()]


def agent_file(root: pathlib.Path, name: str) -> pathlib.Path:
    """The agent's file, or where a new one belongs: in the folder the project already uses."""
    existing = agent_files(root, name)
    if existing:
        return existing[0]
    used = [folder for folder in AGENT_DIRS if (root / folder).is_dir()]
    return root / (used or AGENT_DIRS)[0] / f"{name}.md"


def skill_dir(root: pathlib.Path, name: str) -> pathlib.Path:
    return root / SKILLS_DIR / name
