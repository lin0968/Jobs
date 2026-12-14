from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from jobs_model_server.config import DEV_MOCK, interpolate_env, load_settings, redact
from jobs_model_server.router import Router

ROOT = Path(__file__).resolve().parents[1]
PROFILES = sorted((ROOT / "profiles").glob("*.yaml"))


@pytest.mark.parametrize("profile", ["ollama", "local-llamacpp", "local-vllm-cuda", "runpod"])
def test_qwen_defaults(profile: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RUNPOD_LLM_MODEL", raising=False)
    llm = load_settings(ROOT / "profiles" / f"{profile}.yaml").llm
    route = llm.routes[llm.default]
    assert "qwen3.5-2b" in route.models
    assert route.options["model"] == ("qwen3.5:2b" if profile == "ollama" else "qwen3.5-2b")


def test_interpolate_env() -> None:
    env = {"KEY": "sk-123", "EMPTY": ""}
    data = {
        "a": "${KEY}",
        "b": "Bearer ${KEY}!",
        "c": "${MISSING:-fallback}",
        "d": "${EMPTY:-def}",
        "e": ["${KEY}", 3, {"f": "${MISSING}"}],
    }
    assert interpolate_env(data, env) == {
        "a": "sk-123",
        "b": "Bearer sk-123!",
        "c": "fallback",
        "d": "def",
        "e": ["sk-123", 3, {"f": ""}],
    }


def test_yaml_interpolation_and_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = tmp_path / "c.yaml"
    cfg.write_text(
        """
server: {port: 8001}
llm:
  default: cloud
  routes:
    cloud:
      backend: openai_compat
      models: [deepseek-chat]
      options: {base_url: "https://api.deepseek.com/v1", api_key: "${TEST_DS_KEY}"}
    echo: {backend: echo}
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("TEST_DS_KEY", "sk-secret")
    monkeypatch.setenv("JOBS_MS_SERVER__PORT", "9123")
    monkeypatch.setenv("JOBS_MS_LLM__DEFAULT", "echo")
    monkeypatch.setenv("JOBS_MS_LLM__ROUTES__CLOUD__OPTIONS__BASE_URL", "http://override/v1")
    monkeypatch.setenv("JOBS_MS_AUTH__API_KEYS", '["k1"]')
    s = load_settings(cfg)
    assert s.server.port == 9123
    assert s.llm.default == "echo"
    assert s.llm.routes["cloud"].options["api_key"] == "sk-secret"
    assert s.llm.routes["cloud"].options["base_url"] == "http://override/v1"
    assert s.llm.routes["cloud"].models == ["deepseek-chat"]  # 其他欄位保留
    assert s.auth.api_keys == ["k1"]
    assert s.source == str(cfg)
    shown = redact(s.model_dump())
    assert shown["llm"]["routes"]["cloud"]["options"]["api_key"] == "***"
    assert shown["auth"]["api_keys"] == ["***"]


def test_default_is_dev_mock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)  # 沒有 config.yaml
    s = load_settings()
    assert s.source == "builtin:dev-mock"
    assert s.llm.routes["echo"].backend == "echo"


def test_dev_mock_profile_matches_builtin() -> None:
    data = yaml.safe_load((ROOT / "profiles" / "dev-mock.yaml").read_text(encoding="utf-8"))
    assert data == DEV_MOCK


def test_missing_config_file() -> None:
    with pytest.raises(FileNotFoundError):
        load_settings("does-not-exist.yaml")


def test_invalid_default_route() -> None:
    data = copy.deepcopy(DEV_MOCK)
    data["llm"]["default"] = "nope"
    with pytest.raises(ValueError):
        load_settings(data=data)


def test_unknown_backend() -> None:
    data = copy.deepcopy(DEV_MOCK)
    data["llm"]["routes"]["echo"]["backend"] = "does_not_exist"
    with pytest.raises(ValueError, match="未知"):
        Router(load_settings(data=data))


@pytest.mark.parametrize("profile", PROFILES, ids=lambda p: p.stem)
def test_profiles_load(profile: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RUNPOD_BASE_URL", "https://pod-8001.proxy.runpod.net/v1")
    s = load_settings(profile)
    router = Router(s)  # 可建出所有後端（不啟動子程序）
    for kind in ("llm", "stt", "tts"):
        assert router.resolve(kind, "some-unknown-model").name == s.section(kind).default
    router.launcher.procs.clear()


def test_expected_profiles_exist() -> None:
    names = {p.stem for p in PROFILES}
    assert {"dev-mock", "local-llamacpp", "local-vllm-cuda", "ollama", "cloud-deepseek", "runpod"} <= names


def test_example_config_loads() -> None:
    Router(load_settings(ROOT / "config.example.yaml"))
