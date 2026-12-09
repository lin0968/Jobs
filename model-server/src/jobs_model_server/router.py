"""模型名稱 → 路由 → 後端。"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from .backends import Backend, BackendError, backend_class
from .config import Kind, LaunchConfig, Settings
from .launcher import Launcher, ManagedProcess

KINDS: tuple[Kind, ...] = ("llm", "stt", "tts")


@dataclass
class Route:
    kind: Kind
    name: str
    backend: Backend
    models: list[str]
    launch: LaunchConfig | None = None
    process: ManagedProcess | None = field(default=None, repr=False)

    async def status(self, timeout: float) -> dict[str, Any]:
        info: dict[str, Any] = {"backend": self.backend.name, "models": self.models}
        if self.process is not None:
            ps = self.process.status()
            info["launch"] = ps
            if ps["state"] != "ready":
                info["ok"] = False
                return info
        try:
            info.update(await asyncio.wait_for(self.backend.health(), timeout))
        except asyncio.TimeoutError:
            info.update(ok=False, error="健康檢查逾時")
        except Exception as e:  # noqa: BLE001
            info.update(ok=False, error=repr(e))
        info.setdefault("ok", True)
        return info


class Router:
    def __init__(self, settings: Settings, launcher: Launcher | None = None):
        self.settings = settings
        self.launcher = launcher or Launcher()
        self.routes: dict[Kind, dict[str, Route]] = {k: {} for k in KINDS}
        self.defaults: dict[Kind, str | None] = {}
        for kind in KINDS:
            section = settings.section(kind)
            self.defaults[kind] = section.default
            for name, rc in section.routes.items():
                cls = backend_class(kind, rc.backend)
                route = Route(kind, name, cls(name, rc.options), list(rc.models), rc.launch)
                if rc.launch is not None:
                    route.process = self.launcher.add(f"{kind}-{name}", rc.launch)
                self.routes[kind][name] = route

    def resolve(self, kind: Kind, model: str | None) -> Route:
        """請求的 model 命中某路由的 models（或路由名稱）就用該路由，否則用預設路由。"""
        routes = self.routes[kind]
        if model:
            for r in routes.values():
                if model in r.models:
                    return r
            if model in routes:
                return routes[model]
        default = self.defaults.get(kind)
        if default is None or default not in routes:
            raise BackendError(f"未設定任何 {kind} 路由", status=503, code="no_backend")
        return routes[default]

    def model_list(self) -> list[dict[str, Any]]:
        out = []
        seen: set[tuple[str, str]] = set()
        for kind in KINDS:
            for r in self.routes[kind].values():
                for m in r.models or [r.name]:
                    if (kind, m) in seen:
                        continue
                    seen.add((kind, m))
                    out.append(
                        {
                            "id": m,
                            "object": "model",
                            "created": 0,
                            "owned_by": "jobs-model-server",
                            # 以下為擴充欄位
                            "kind": kind,
                            "route": r.name,
                            "backend": r.backend.name,
                            "default": r.name == self.defaults.get(kind),
                        }
                    )
        return out

    async def health(self) -> dict[str, Any]:
        timeout = self.settings.server.health_timeout
        result: dict[str, Any] = {}
        all_ok = True
        for kind in KINDS:
            names = list(self.routes[kind])
            statuses = await asyncio.gather(*(self.routes[kind][n].status(timeout) for n in names))
            routes = dict(zip(names, statuses))
            default = self.defaults.get(kind)
            ok = bool(default and routes.get(default, {}).get("ok"))
            all_ok = all_ok and ok
            result[kind] = {
                "ok": ok,
                "default": default,
                "backend": self.routes[kind][default].backend.name if default in self.routes[kind] else None,
                "routes": routes,
            }
        return {"ok": all_ok, **result}

    async def start(self) -> None:
        await self.launcher.start_all()

    async def aclose(self) -> None:
        for kind in KINDS:
            for r in self.routes[kind].values():
                await r.backend.aclose()
        self.launcher.stop_all()
