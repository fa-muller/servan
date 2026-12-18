import json

import pytest

from servan.config import ConfigError
from servan.rendering import SyncService


def test_sync_renders_and_rewrites(cfg_dir, project):
    results = SyncService().sync(project)
    payload = json.loads((project / "opencode.json").read_text())
    assert payload["model"] == "ollama/qwen3-coder:30b"
    assert "ollama" in payload["provider"] and "anthropic" not in payload["provider"]
    assert payload["provider"]["ollama"]["options"]["apiKey"] == "ollama"
    agent = (project / ".opencode/agent/engineer.md").read_text()
    assert "model: ollama/qwen3-coder:30b" in agent
    assert any(r.summary.startswith("engineer ->") for r in results)


def test_project_override(cfg_dir, project):
    (project / ".servan.toml").write_text('profile = "test"\n[roles]\nengineer = "api/sonnet"\n')
    SyncService().sync(project)
    agent = (project / ".opencode/agent/engineer.md").read_text()
    assert "model: anthropic/claude-sonnet-5" in agent


def test_deterministic_output(cfg_dir, project):
    SyncService().sync(project)
    first = (project / "opencode.json").read_text()
    SyncService().sync(project)
    assert (project / "opencode.json").read_text() == first


def test_context_size_reaches_opencode(cfg_dir, project):
    models = cfg_dir / "models.toml"
    models.write_text(models.read_text().replace('"qwen3-coder:30b" }',
                                                 '"qwen3-coder:30b", ctx = 32768 }'))
    SyncService().sync(project)
    payload = json.loads((project / "opencode.json").read_text())
    known = payload["provider"]["ollama"]["models"]
    assert known["qwen3-coder:30b"]["limit"] == {"context": 32768, "output": 8192}
    assert "limit" not in known["qwen2.5-coder:7b"]


def test_sync_keeps_the_keys_of_opencode_json_it_does_not_own(cfg_dir, project):
    own = {"mcp": {"docs": {"type": "remote", "url": "https://example.com"}},
           "model": "stale/model", "permission": {"bash": "ask"}}
    (project / "opencode.json").write_text(json.dumps(own))
    SyncService().sync(project)
    first = (project / "opencode.json").read_text()
    payload = json.loads(first)
    assert list(payload) == ["$schema", "provider", "model", "mcp", "permission"]
    assert payload["model"] == "ollama/qwen3-coder:30b"
    assert payload["mcp"] == own["mcp"] and payload["permission"] == own["permission"]
    assert not any(a.changed for a in SyncService().sync(project))
    assert (project / "opencode.json").read_text() == first


@pytest.mark.parametrize("content", ["{ not json", '["a list"]'])
def test_an_opencode_json_sync_cannot_read_is_left_alone(cfg_dir, project, content):
    (project / "opencode.json").write_text(content)
    with pytest.raises(ConfigError, match=r"opencode\.json"):
        SyncService().sync(project)
    assert (project / "opencode.json").read_text() == content


def test_a_literal_key_is_not_copied_for_a_provider_outside_the_own_network(cfg_dir, project):
    providers = cfg_dir / "providers.toml"
    providers.write_text(providers.read_text().replace(
        "http://localhost:11434/v1", "https://api.example.com/v1").replace("ollama\"", "sk-1\""))
    with pytest.raises(ConfigError, match="api_key_env"):
        SyncService().sync(project)
    assert not (project / "opencode.json").exists()


def test_agent_files_follow_the_profile_in_both_folders_opencode_reads(cfg_dir, project):
    (project / ".opencode/agents").mkdir()
    (project / ".opencode/agents/reviewer.md").write_text("---\nmodel: PLACEHOLDER\n---\nreview\n")
    SyncService().sync(project)
    assert "model: ollama/qwen3-coder:30b" in (project / ".opencode/agent/engineer.md").read_text()
    assert "model: ollama/qwen2.5-coder:7b" in (
        project / ".opencode/agents/reviewer.md").read_text()


def test_an_agent_file_without_a_model_line_gets_one(cfg_dir, project):
    agent = project / ".opencode/agent/engineer.md"
    agent.write_text("---\ndescription: x\nmode: all\n---\nprompt\n")
    assert any(a.changed for a in SyncService().sync(project, check=True))
    SyncService().sync(project)
    assert agent.read_text() == (
        "---\ndescription: x\nmode: all\nmodel: ollama/qwen3-coder:30b\n---\nprompt\n")


def test_an_agent_file_that_is_only_a_prompt_gets_a_head_with_the_model(cfg_dir, project):
    agent = project / ".opencode/agent/engineer.md"
    agent.write_text("just a prompt\n")
    SyncService().sync(project)
    assert agent.read_text() == "---\nmodel: ollama/qwen3-coder:30b\n---\njust a prompt\n"


def test_an_agent_file_with_an_unclosed_head_is_a_config_error(cfg_dir, project):
    agent = project / ".opencode/agent/engineer.md"
    content = "---\nmodel: x\nnever closed\n"
    agent.write_text(content)
    with pytest.raises(ConfigError, match=r"engineer\.md.*never closes"):
        SyncService().sync(project)
    assert agent.read_text() == content and not (project / "opencode.json").exists()


def test_frontmatter_may_end_with_the_file(cfg_dir, project):
    agent = project / ".opencode/agent/engineer.md"
    agent.write_text("---\nmodel: PLACEHOLDER\n---")
    SyncService().sync(project)
    assert agent.read_text() == "---\nmodel: ollama/qwen3-coder:30b\n---"
