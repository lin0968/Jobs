"""設定載入：YAML 檔 + 環境變數覆寫 + `${ENV}` 內插。

優先順序（高 → 低）：
1. CLI 參數（`serve --host/--port`，只影響 server 區段）
2. 環境變數 `JOBS_MS_*`，巢狀欄位以 `__` 分隔，例如
   `JOBS_MS_SERVER__PORT=9000`、`JOBS_MS_LLM__DEFAULT=cloud`、
   `JOBS_MS_LLM__ROUTES__MAIN__OPTIONS__BASE_URL=http://...`、
   `JOBS_MS_AUTH__API_KEYS='["k1","k2"]'`（清單/物件用 JSON）
3. YAML 設定檔（`--config`、`JOBS_MS_CONFIG`、目前目錄的 `config.yaml`）
4. 內建預設值（等同 `profiles/dev-mock.yaml`：全部 echo / mock）

YAML 字串中的 `${VAR}` / `${VAR:-預設值}` 會以環境變數取代，讓 API 金鑰不必寫進檔案。
注意：環境變數名稱不分大小寫，因此路由名稱請一律使用小寫。
"""

from __future__ import annotations

import copy
import logging
import os
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

log = logging.getLogger(__name__)

ENV_PREFIX = "JOBS_MS_"
DEFAULT_CONFIG_FILE = "config.yaml"

Kind = Literal["llm", "stt", "tts"]


class LaunchConfig(BaseModel):
    """讓 model-server 以子程序啟動本地引擎（llama-server、vllm serve…）。"""

    model_config = ConfigDict(extra="forbid")

    command: list[str]
    cwd: str | None = None
    env: dict[str, str] = Field(default_factory=dict)
    # 輪詢此網址直到回應 HTTP 200～399 才算就緒；不填則程序啟動後即視為就緒
    ready_url: str | None = None
    ready_timeout: float = 600.0
    # 子程序輸出寫入的檔案；不填則寫到 logs/<kind>-<route>.log
    log_file: str | None = None


class RouteConfig(BaseModel):
    """一條路由：某些模型名稱 → 某個後端（含後端專屬選項）。"""

    model_config = ConfigDict(extra="forbid")

    backend: str
    # 這條路由對外提供的模型名稱（/v1/models 會列出）；請求的 model 命中任一名稱就走這條
    models: list[str] = Field(default_factory=list)
    # 後端專屬選項（base_url、api_key、model、model_size…），見各後端說明
    options: dict[str, Any] = Field(default_factory=dict)
    launch: LaunchConfig | None = None


class SectionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 未知模型名稱時使用的路由；不填則取第一條
    default: str | None = None
    routes: dict[str, RouteConfig] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_default(self) -> "SectionConfig":
        if self.routes:
            if self.default is None:
                self.default = next(iter(self.routes))
            elif self.default not in self.routes:
                raise ValueError(f"default 路由 {self.default!r} 不存在；可用：{list(self.routes)}")
        return self


class ServerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str = "127.0.0.1"
    port: int = 8001
    log_level: str = "info"
    # 允許跨來源呼叫的來源（一般不需要：只有 agent 會呼叫）
    cors_origins: list[str] = Field(default_factory=list)
    # /health 對每個後端探測的逾時秒數
    health_timeout: float = 3.0


class AuthConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 非空時，除 /health 外的端點都需要 `Authorization: Bearer <key>`
    api_keys: list[str] = Field(default_factory=list)


# 內建預設設定 = profiles/dev-mock.yaml（測試會檢查兩者一致）
DEV_MOCK: dict[str, Any] = {
    "llm": {
        "default": "echo",
        "routes": {"echo": {"backend": "echo", "models": ["echo"]}},
    },
    "stt": {
        "default": "mock",
        "routes": {
            "mock": {
                "backend": "mock",
                "models": ["whisper-1", "mock-stt"],
                "options": {"text": "你好，這是模擬的語音辨識結果。"},
            }
        },
    },
    "tts": {
        "default": "mock",
        "routes": {
            "mock": {
                "backend": "mock",
                "models": ["tts-1", "mock-tts"],
                "options": {"duration": 0.3, "frequency": 440},
            }
        },
    },
}


class Settings(BaseSettings):
    """完整設定。以 `load_settings()` 建立。"""

    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX,
        env_nested_delimiter="__",
        case_sensitive=False,
        extra="ignore",
    )

    server: ServerConfig = Field(default_factory=ServerConfig)
    auth: AuthConfig = Field(default_factory=AuthConfig)
    llm: SectionConfig = Field(default_factory=SectionConfig)
    stt: SectionConfig = Field(default_factory=SectionConfig)
    tts: SectionConfig = Field(default_factory=SectionConfig)
    # 設定檔來源（僅供顯示）
    source: str = "builtin:dev-mock"

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # 環境變數優先於 YAML（以 init 參數傳入）
        return (env_settings, init_settings)

    def section(self, kind: Kind) -> SectionConfig:
        return getattr(self, kind)


_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def interpolate_env(value: Any, environ: dict[str, str] | None = None) -> Any:
    """遞迴把字串中的 `${VAR}` / `${VAR:-default}` 換成環境變數值。

    變數未設定且沒有預設值時換成空字串並記錄警告。
    """
    env = os.environ if environ is None else environ

    if isinstance(value, str):

        def repl(m: re.Match[str]) -> str:
            name, default = m.group(1), m.group(2)
            if name in env and env[name] != "":
                return env[name]
            if default is not None:
                return default
            log.warning("設定中的環境變數 %s 未設定，以空字串取代", name)
            return ""

        return _ENV_PATTERN.sub(repl, value)
    if isinstance(value, dict):
        return {k: interpolate_env(v, env) for k, v in value.items()}
    if isinstance(value, list):
        return [interpolate_env(v, env) for v in value]
    return value


def read_yaml(path: str | Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"設定檔 {path} 的最上層必須是對應表（mapping）")
    return data


def resolve_config_path(path: str | Path | None) -> Path | None:
    """決定要讀哪個設定檔；都沒有時回傳 None（使用內建 dev-mock）。"""
    if path:
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"找不到設定檔：{p}")
        return p
    env_path = os.environ.get(ENV_PREFIX + "CONFIG")
    if env_path:
        p = Path(env_path)
        if not p.is_file():
            raise FileNotFoundError(f"找不到設定檔（{ENV_PREFIX}CONFIG）：{p}")
        return p
    p = Path(DEFAULT_CONFIG_FILE)
    return p if p.is_file() else None


def load_settings(
    path: str | Path | None = None,
    data: dict[str, Any] | None = None,
    environ: dict[str, str] | None = None,
) -> Settings:
    """載入設定。

    - `data` 有給時直接使用（測試用），否則讀 `path` / `JOBS_MS_CONFIG` / `config.yaml`，
      都沒有時使用內建 dev-mock。
    - 讀到的資料先做 `${ENV}` 內插，再交給 pydantic-settings 套用 `JOBS_MS_*` 覆寫。
    """
    if data is not None:
        raw, source = copy.deepcopy(data), "inline"
    else:
        p = resolve_config_path(path)
        if p is None:
            raw, source = copy.deepcopy(DEV_MOCK), "builtin:dev-mock"
        else:
            raw, source = read_yaml(p), str(p)
    raw = interpolate_env(raw, environ)
    raw["source"] = source
    return Settings(**raw)


SECRET_KEYS = {"api_key", "api_keys", "authorization", "token", "password"}


def redact(value: Any) -> Any:
    """把設定中看起來像秘密的值遮蔽（`check-config` 與日誌用）。"""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if str(k).lower() in SECRET_KEYS and v:
                out[k] = ["***"] * len(v) if isinstance(v, list) else "***"
            else:
                out[k] = redact(v)
        return out
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value
