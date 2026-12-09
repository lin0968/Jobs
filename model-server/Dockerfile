# Ssun JOBS model-server 映像（RunPod / 雲端主機用）
#
# 這是 CPU 基底版本：可跑 echo/mock、轉發雲端、faster-whisper（CPU）。
# GPU（CUDA）作法擇一：
#   1. vLLM：把 FROM 改成 vllm/vllm-openai:<版本>（已含 CUDA、PyTorch、vllm），
#      保留下方安裝步驟，並以 JOBS_MS_CONFIG=/app/profiles/local-vllm-cuda.yaml 啟動，
#      model-server 會自動以子程序啟動 `vllm serve`。
#      注意 vllm 映像的 ENTRYPOINT 是 vllm 本身，需在最後覆寫 ENTRYPOINT。
#   2. llama.cpp：以 ghcr.io/ggml-org/llama.cpp:server-cuda 為基底（llama-server 已在映像中），
#      另外安裝 python3 / pip 後同下方步驟，使用 local-llamacpp.yaml，並把 GGUF 放到掛載的 /workspace/models。
#   faster-whisper 使用 CUDA 需 cuBLAS 與 cuDNN 9（nvidia/cuda:12.x-cudnn-runtime 基底已具備）。
#
# 建置：docker build -t jobs-model-server .
# 執行：docker run -p 8001:8001 -e JOBS_MS_AUTH__API_KEYS='["change-me"]' jobs-model-server
# 對外開放一定要設定 api_keys；RunPod 請在 Pod 設定中開放 HTTP 埠 8001。

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    JOBS_MS_CONFIG=/app/profiles/dev-mock.yaml \
    HF_HOME=/workspace/models/hf

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY profiles ./profiles

# 預設安裝本機 STT 與硬體偵測；只做轉發可改成 pip install .
RUN pip install ".[stt-local,hardware]"

EXPOSE 8001

# 模型與日誌放 /workspace（RunPod 的持久化磁碟）；相對路徑以此為工作目錄
WORKDIR /workspace
CMD ["python", "-m", "jobs_model_server", "serve", "--host", "0.0.0.0", "--port", "8001"]
