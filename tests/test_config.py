import pytest
from pydantic import ValidationError

from servan.config import ConfigError, ConfigLoader, ProjectConfig, ProviderConfig, Zone
from servan.team import TeamResolver


def test_load_merge(cfg_dir):
    cfg = ConfigLoader().load_global()
    assert set(cfg.models) == {"local/coder", "local/small", "api/sonnet"}
    assert cfg.council.max_cycles == 2
    assert cfg.warden.soft == 0.70


def test_unknown_profile(cfg_dir, project):
    cfg = ConfigLoader().load_global()
    with pytest.raises(ConfigError, match="unknown profile"):
        TeamResolver(cfg).resolve(ProjectConfig(profile="nope"))


def test_cross_validation_unknown_provider(cfg_dir):
    models = cfg_dir / "models.toml"
    models.write_text(models.read_text().replace('provider = "ollama"', 'provider = "ghost"', 1))
    with pytest.raises(ConfigError, match="unknown provider"):
        ConfigLoader().load_global()


def test_missing_layer(cfg_dir):
    (cfg_dir / "models.toml").unlink()
    with pytest.raises(ConfigError, match="missing"):
        ConfigLoader().load_global()


def test_schema_guard(cfg_dir):
    path = cfg_dir / "providers.toml"
    path.write_text(path.read_text().replace("schema = 1", "schema = 2"))
    with pytest.raises(ConfigError, match="schema"):
        ConfigLoader().load_global()


def test_openai_compatible_requires_base_url(cfg_dir):
    path = cfg_dir / "providers.toml"
    path.write_text(path.read_text().replace('base_url = "http://localhost:11434/v1"\n', ""))
    with pytest.raises(ConfigError, match="base_url"):
        ConfigLoader().load_global()


@pytest.mark.parametrize("url", [
    "http://localhost:11434/v1", "http://192.168.1.5:8080/v1", "http://gpu-box:8000/v1",
    "http://box.tailnet.ts.net/v1", "http://100.101.102.103:11434/v1", "http://2130706433/v1"])
def test_addresses_in_the_own_network_may_be_local(url):
    assert ProviderConfig(kind="openai-compatible", base_url=url, zone="local").zone is Zone.LOCAL


@pytest.mark.parametrize("url", [
    "https://api.example.com/v1", "http://8.8.8.8/v1", "http://134744072/v1",
    "http://0x08080808/v1", "http://100.128.0.1/v1"])
def test_public_addresses_are_never_local_however_they_are_written(url):
    with pytest.raises(ValidationError, match="not an address on this machine"):
        ProviderConfig(kind="openai-compatible", base_url=url, zone="local")


def test_local_zone_without_an_address_names_the_fix():
    with pytest.raises(ValidationError, match="needs a base_url"):
        ProviderConfig(kind="builtin", zone="local")


@pytest.mark.parametrize("value", ["true", "1.0", '"1"'])
def test_schema_has_to_be_the_number(cfg_dir, value):
    path = cfg_dir / "providers.toml"
    path.write_text(path.read_text().replace("schema = 1", f"schema = {value}"))
    with pytest.raises(ConfigError, match="schema"):
        ConfigLoader().load_global()


@pytest.mark.parametrize("raw", ['profile = "test"\n'.encode("utf-16"),
                                 b"\xef\xbb\xbf" + b'profile = "test"\n',
                                 'profile = "café"\n'.encode("latin-1")])
def test_project_file_in_another_encoding_names_the_fix(tmp_path, raw):
    (tmp_path / ".servan.toml").write_bytes(raw)
    with pytest.raises(ConfigError, match="save it as UTF-8 without a byte order mark"):
        ConfigLoader(tmp_path).load_project(tmp_path)
