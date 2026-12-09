"""命令列：

    python -m jobs_model_server detect                      # 印出硬體偵測與建議（JSON）
    python -m jobs_model_server serve [--config F] [--host H] [--port P]
    python -m jobs_model_server check-config [--config F]   # 印出合併後的設定（秘密已遮蔽）
"""

from __future__ import annotations

import argparse
import json
import logging
import sys


def _utf8_stdout() -> None:
    # Windows 主控台預設編碼可能不是 UTF-8，避免中文輸出出錯
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _utf8_stdout()
    parser = argparse.ArgumentParser(prog="jobs_model_server", description="Ssun JOBS model-server")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("detect", help="偵測硬體並給出建議的 profile")

    p_serve = sub.add_parser("serve", help="啟動 API 服務")
    p_serve.add_argument("--config", help="YAML 設定檔（預設 JOBS_MS_CONFIG 或 ./config.yaml，都沒有則用內建 dev-mock）")
    p_serve.add_argument("--host", help="綁定位址（預設 127.0.0.1）")
    p_serve.add_argument("--port", type=int, help="連接埠（預設 8001）")
    p_serve.add_argument("--log-level", help="日誌等級（預設 info）")

    p_check = sub.add_parser("check-config", help="印出合併後的設定（秘密已遮蔽）")
    p_check.add_argument("--config")

    args = parser.parse_args(argv)

    if args.cmd == "detect":
        from .hardware import detect

        print(json.dumps(detect(), ensure_ascii=False, indent=2))
        return 0

    from .config import load_settings, redact

    if args.cmd == "check-config":
        s = load_settings(args.config)
        print(json.dumps(redact(s.model_dump()), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "serve":
        import uvicorn

        from .app import create_app

        settings = load_settings(args.config)
        if args.host:
            settings.server.host = args.host
        if args.port:
            settings.server.port = args.port
        if args.log_level:
            settings.server.log_level = args.log_level
        level = settings.server.log_level.upper()
        logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        if settings.server.host not in ("127.0.0.1", "localhost", "::1") and not settings.auth.api_keys:
            logging.getLogger(__name__).warning(
                "綁定 %s 但未設定 auth.api_keys：任何能連到此埠的人都能使用模型", settings.server.host
            )
        logging.getLogger(__name__).info("設定來源：%s", settings.source)
        uvicorn.run(
            create_app(settings),
            host=settings.server.host,
            port=settings.server.port,
            log_level=settings.server.log_level.lower(),
        )
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
