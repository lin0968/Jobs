"""本地引擎子程序管理：依路由的 `launch` 設定啟動（llama-server、vllm serve…），
輪詢 ready_url 等待就緒，服務關閉時結束整個程序樹。跨平台（Windows / Linux / macOS）。
"""

from __future__ import annotations

import asyncio
import atexit
import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from .config import LaunchConfig

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"


class ManagedProcess:
    def __init__(self, name: str, cfg: LaunchConfig, log_dir: Path):
        self.name = name
        self.cfg = cfg
        self.log_path = Path(cfg.log_file) if cfg.log_file else log_dir / f"{name}.log"
        self.proc: subprocess.Popen[bytes] | None = None
        self.state = "stopped"  # stopped / starting / ready / failed / exited
        self.error: str | None = None
        self.started_at: float | None = None
        self._log_fh: Any = None

    def start(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_fh = open(self.log_path, "ab")  # noqa: SIM115 — 存活期間持續寫入
        env = {**os.environ, **{k: str(v) for k, v in self.cfg.env.items()}}
        kwargs: dict[str, Any] = {}
        if IS_WINDOWS:
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        else:
            kwargs["start_new_session"] = True  # 自成行程群組，關閉時可整組結束
        log.info("啟動 %s：%s（日誌 %s）", self.name, " ".join(self.cfg.command), self.log_path)
        try:
            self.proc = subprocess.Popen(
                self.cfg.command,
                cwd=self.cfg.cwd or None,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=self._log_fh,
                stderr=subprocess.STDOUT,
                **kwargs,
            )
        except OSError as e:
            self.state, self.error = "failed", f"無法啟動：{e}"
            log.error("%s %s", self.name, self.error)
            return
        self.started_at = time.time()
        self.state = "starting" if self.cfg.ready_url else "ready"

    async def wait_ready(self) -> None:
        if self.state != "starting" or not self.cfg.ready_url:
            return
        deadline = time.monotonic() + self.cfg.ready_timeout
        async with httpx.AsyncClient(timeout=5.0) as client:
            while time.monotonic() < deadline:
                if self.proc is None or self.proc.poll() is not None:
                    self.state = "exited"
                    self.error = f"程序提前結束（代碼 {self.proc.returncode if self.proc else '?'}），見 {self.log_path}"
                    log.error("%s %s", self.name, self.error)
                    return
                try:
                    r = await client.get(self.cfg.ready_url)
                    if 200 <= r.status_code < 400:
                        self.state = "ready"
                        log.info("%s 已就緒（%.1f 秒）", self.name, time.time() - (self.started_at or time.time()))
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(1.0)
        self.state, self.error = "failed", f"{self.cfg.ready_timeout:.0f} 秒內未就緒：{self.cfg.ready_url}"
        log.error("%s %s", self.name, self.error)

    def status(self) -> dict[str, Any]:
        if self.proc is not None and self.proc.poll() is not None and self.state in ("starting", "ready"):
            self.state = "exited"
            self.error = f"程序已結束（代碼 {self.proc.returncode}），見 {self.log_path}"
        return {
            "state": self.state,
            "pid": self.proc.pid if self.proc else None,
            "error": self.error,
            "log": str(self.log_path),
        }

    def stop(self, timeout: float = 10.0) -> None:
        proc = self.proc
        if proc is None or proc.poll() is not None:
            self._close_log()
            return
        log.info("結束 %s（pid %s）", self.name, proc.pid)
        try:
            if IS_WINDOWS:
                # /T 連子程序一起結束（vllm、llama-server 可能再開子程序）
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
            else:
                os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, ProcessLookupError, PermissionError, OSError):
            try:
                if not IS_WINDOWS:
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                log.warning("無法結束 %s（pid %s）", self.name, proc.pid)
        self.state = "stopped"
        self._close_log()

    def _close_log(self) -> None:
        if self._log_fh:
            self._log_fh.close()
            self._log_fh = None


class Launcher:
    def __init__(self, log_dir: str | Path = "logs"):
        self.log_dir = Path(log_dir)
        self.procs: dict[str, ManagedProcess] = {}
        self._tasks: list[asyncio.Task[None]] = []
        atexit.register(self.stop_all)  # 保險：例外結束時也清掉子程序

    def add(self, name: str, cfg: LaunchConfig) -> ManagedProcess:
        mp = ManagedProcess(name, cfg, self.log_dir)
        self.procs[name] = mp
        return mp

    async def start_all(self) -> None:
        """啟動所有子程序；等待就緒在背景進行，不阻擋服務啟動（/health 會顯示 starting）。"""
        for mp in self.procs.values():
            mp.start()
            self._tasks.append(asyncio.create_task(mp.wait_ready()))

    async def wait_all(self) -> None:
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    def stop_all(self) -> None:
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()
        for mp in self.procs.values():
            mp.stop()
