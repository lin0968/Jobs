"""程式設定。要對比模型時，只改 MODEL 這一行再重開程式即可。"""

APP_NAME = "小賈維斯"
APP_VERSION = "0.1.0"
JOBS_BRAND = "Ssun"             # Ssun JOBS 介面左上角的品牌字
JOBS_CANVAS = (1280, 892)       # 介面設計稿尺寸（PDF 畫面比例），實際依視窗等比縮放

# ── 模型 ────────────────────────────────────────────────────────────
# 平常在設定頁的「模型來源」切換（本機 0.8B／2B／4B、OpenAI 相容 API、Claude API）。
# 這裡是新安裝的預設值，以及雲端版、測試腳本用的模型。
MODEL = "4b"              # "0.8b"、"2b" 或 "4b"
LOCAL_ORDER = ["0.8b", "2b", "4b"]      # 設定頁的排列順序

# 雲端 API（使用者在設定頁填金鑰；金鑰用 Windows DPAPI 加密存在 data/secrets.json）
OPENAI_BASE = "https://api.openai.com/v1"
CLAUDE_MODEL = "claude-opus-5-5"
CLAUDE_MODELS = [
    ("claude-opus-5-5", "Claude Opus 5.5（最聰明）"),
    ("claude-sonnet-5-5", "Claude Sonnet 5.5（速度與能力平衡）"),
    ("claude-haiku-5-5", "Claude Haiku 5.5（最快、最便宜）"),
]

# ── 投機解碼 ────────────────────────────────────────────────────────
# "auto"         用下方 MODELS 裡每個模型實測最快的設定（"spec" 欄位）
# "draft-mtp"    用模型內建的 MTP 頭預測後面幾個 token（不需第二個模型）
# "draft-simple" 用 DRAFT_MODEL 當草稿模型（傳統做法）
# "none"         關閉
#
# 實測（RTX 4070、Vulkan、llama.cpp b12651、tools/bench.py）：
#   4B   ：關閉 100 token/秒；draft-mtp 預測 1 個 113、2 個 111、3 個 98；
#          draft-simple（0.8B 當草稿）42
#   2B   ：關閉 190 token/秒；draft-mtp 預測 1～3 個 166／144／133
#   0.8B ：關閉 300 token/秒；draft-mtp 預測 1～3 個 237／225／226
# 只用 CPU（i7-14700KF，tools/bench.py cpu）：生成／讀提示
#   4B   ：關閉 12.3、draft-mtp 1 個 14.6 token/秒；讀提示約 180 token/秒
#   2B   ：關閉 26.8、draft-mtp 1～3 個 29.4／27.8／24.6；讀提示約 450
#   0.8B ：關閉 52.7、draft-mtp 1 個 54.0；讀提示約 900
# 模型可以用 "spec_cpu" 另外指定只用 CPU 時的設定。
SPEC_TYPE = "auto"
SPEC_DRAFT_N_MAX = 1        # 每次最多預測幾個 token（SPEC_TYPE 不是 "auto" 時使用）
DRAFT_MODEL = "0.8b"        # 只有 SPEC_TYPE = "draft-simple" 時會用到

# ── 推論後端 ────────────────────────────────────────────────────────
BACKEND = "auto"            # "auto"（先 Vulkan，不行就 CPU）/ "vulkan" / "cpu"；設定頁可改成「只用 CPU」
CONTEXT = 8192              # 上下文長度（token）
TEMPERATURE = 0.7
MAX_TOKENS = 1024
FORCE_TRADITIONAL = True    # 把回覆裡的簡體字轉成繁體；想讓 AI 用簡體回答就改成 False

# ── 網路搜尋 ────────────────────────────────────────────────────────
# AI 判斷需要最新資訊時，會在背景用 DuckDuckGo 搜尋（免費、不需金鑰），介面上不會顯示。
# 沒有網路或搜尋不可用時自動略過，照常回答。開啟時搜尋關鍵字會送到 DuckDuckGo。
WEB_SEARCH = True           # 改成 False 就完全離線
SEARCH_REGION = "tw-tzh"    # 搜尋結果的地區與語言
SEARCH_TIMEOUT = 5          # 秒
SEARCH_RESULTS = 5          # 給模型看前幾筆結果

DEFAULT_SYSTEM_PROMPT = (
    "你是「{name}」，一個在使用者電腦上運作的語音助理。"
    "一律使用繁體中文、口語化地回答，內容簡短扼要，適合直接唸出來；"
    "不要使用表情符號、Markdown 標記或條列符號。"
)

_HF = "https://huggingface.co/{repo}/resolve/main/{file}"

# 每個檔案：(下載網址, 存放的相對路徑, 位元組數, SHA256)
MODELS = {
    "4b": {
        "label": "Qwen3.5-4B",
        "spec": ("draft-mtp", 1),       # SPEC_TYPE = "auto" 時用的 (方式, 預測個數)
        "files": [
            (_HF.format(repo="unsloth/Qwen3.5-4B-MTP-GGUF", file="Qwen3.5-4B-Q4_K_M.gguf"),
             "llm-4b/Qwen3.5-4B-Q4_K_M.gguf", 2834975040,
             "3874209241c9a397e2f62cd3f70f80fd2dfbf0dfccb6838416bdb48a714e8630"),
            (_HF.format(repo="unsloth/Qwen3.5-4B-MTP-GGUF", file="mmproj-F16.gguf"),
             "llm-4b/mmproj-F16.gguf", 672423488,
             "d63b1a847fe9cd52e8e1525008cd33703821299f5a9eae40b2865426208767e7"),
        ],
    },
    "2b": {
        "label": "Qwen3.5-2B",
        "spec": ("none", 0),            # 顯示卡上開投機解碼反而變慢
        "spec_cpu": ("draft-mtp", 1),   # 只用 CPU 時預測 1 個比較快
        "files": [
            (_HF.format(repo="unsloth/Qwen3.5-2B-MTP-GGUF", file="Qwen3.5-2B-Q4_K_M.gguf"),
             "llm-2b/Qwen3.5-2B-Q4_K_M.gguf", 1329851808,
             "18c92228fc1498a02506f64593f7cc8cc02f406f732a217c6ba99ad1254d4f0b"),
            (_HF.format(repo="unsloth/Qwen3.5-2B-MTP-GGUF", file="mmproj-F16.gguf"),
             "llm-2b/mmproj-F16.gguf", 668227136,
             "6385ece50b2c6898e417170867b5a05fb8a0bb1c205f2e7e4e0698e51c0b65c8"),
        ],
    },
    "0.8b": {
        "label": "Qwen3.5-0.8B",
        "spec": ("none", 0),            # 這個模型開投機解碼反而變慢
        "files": [
            (_HF.format(repo="unsloth/Qwen3.5-0.8B-MTP-GGUF", file="Qwen3.5-0.8B-Q4_K_M.gguf"),
             "llm-0.8b/Qwen3.5-0.8B-Q4_K_M.gguf", 549698976,
             "ac7c9d7a1b3e3695bb3bd50f8ceaa97f9c93e99ccc3d3d1a620301b6dd6d3d86"),
            (_HF.format(repo="unsloth/Qwen3.5-0.8B-MTP-GGUF", file="mmproj-F16.gguf"),
             "llm-0.8b/mmproj-F16.gguf", 204987104,
             "ea8519d0c6240e465a0265d6912f73d750a17ca7d42150281b778b8b59f05798"),
        ],
    },
}

WHISPER_FILE = (
    _HF.format(repo="ggerganov/whisper.cpp", file="ggml-small.bin"),
    "whisper/ggml-small.bin", 487601967,
    "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b",
)

# 朗讀模型是壓縮檔，下載後解開到 models/tts/<TTS_DIR>/
TTS_DIR = "vits-melo-tts-zh_en"
TTS_ARCHIVE = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-melo-tts-zh_en.tar.bz2",
    "tts/vits-melo-tts-zh_en.tar.bz2", 167006755,
    "e58351ed7149f290a54534538badd4077cdbe6fddc964b24d0bee870415d1514",
)

# ── 喚醒詞與聲紋（sherpa-onnx，全部在本機運算，不連網）──────────────────
WAKE_WORD = "小賈維斯"       # 預設喚醒詞，可在設定頁修改（中文或英文，三個字以上）
_SHERPA = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
# 關鍵詞偵測模型（壓縮檔，只解出 KWS_MODEL 這一組檔案到 models/wake/<KWS_DIR>/）
KWS_DIR = "sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20"
KWS_MODEL = "epoch-13-avg-2-chunk-16-left-64"
KWS_ARCHIVE = (
    _SHERPA + f"kws-models/{KWS_DIR}.tar.bz2", f"wake/{KWS_DIR}.tar.bz2", 32885699,
    "68447f4fbc67e70eee3a93961f36e81e98f47aef73ce7e7ca00885c6cd3616a6",
)
# 聲紋（說話人特徵）模型：3D-Speaker CAM++，中英文
SPEAKER_FILE = (
    _SHERPA + "speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
    "wake/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx", 28281165,
    "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b",
)
# 語音偵測（判斷指令什麼時候說完）：Silero VAD
VAD_FILE = (
    _SHERPA + "asr-models/silero_vad.onnx", "wake/silero_vad.onnx", 643854,
    "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
)
