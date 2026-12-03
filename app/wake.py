"""喚醒詞與聲紋：sherpa-onnx 的關鍵詞偵測、說話人特徵與語音偵測，全部在本機運算，不連網。

流程（背景執行緒 WakeWorker）：
  聆聽：麥克風聲音持續送進關鍵詞偵測（所有使用者的喚醒詞一起偵測）；聽到喚醒詞時，
        取最近約 2 秒的聲音算聲紋，在用這個喚醒詞的使用者裡找最像的（見 profiles.py）。
  指令：喚醒後繼續收音，語音偵測判斷說完（停頓約 0.6 秒）就把整段聲音交給主視窗辨識。
  錄聲紋：同樣聽喚醒詞，但每聽到一次就把那段聲音的聲紋交給錄製視窗。
"""
import queue
import re
import time
from collections import deque
from pathlib import Path

import numpy as np
from PySide6.QtCore import QThread, Signal

import config
from .audio import RATE
from .paths import MODELS, inside
from .zh import to_simplified

# 靈敏度 1～5 → (搜尋寬度 max_active_paths, 觸發門檻)。寬度越大、門檻越低越容易喚醒。
# 實測（4 種合成語音 × 3 種語速 × 4 句含喚醒詞的話，每段再錯開 16 種起始位置＝768 次；
#       不含喚醒詞的對話 192 句 × 4 種起始位置＝768 次）：
#   1：喚醒 88.5%、誤觸 0　2：96.2%、0　3：97.7%、0　4：100%、0　5：100%、2 次（「加維斯」這類近音）
# 預設用 4。真人在一般麥克風前比合成語音難辨認，叫不醒就調高，常被誤觸就調低或錄聲紋。
SENSITIVITY = {1: (16, 0.30), 2: (32, 0.25), 3: (32, 0.15), 4: (64, 0.10), 5: (128, 0.05)}
RING_SECONDS = 2.0          # 聽到喚醒詞時，取最近幾秒的聲音算聲紋
PHASE_SHIFT = 0.8           # 第二條偵測串流錯開的秒數（模型的處理週期約 1.6 秒，錯開一半）
DEDUPE_SECONDS = 1.5        # 一條串流聽到喚醒詞後，這段時間內另一條再聽到視為同一句
_NUDGE = object()           # 放進佇列只為了叫醒背景執行緒
COMMAND_WAIT = 5.0          # 喚醒後幾秒內沒開口就回到待命
COMMAND_MAX = 15.0          # 一句指令最長幾秒（從開口算起）
COMMAND_PREROLL = 1.0       # 還沒開口時只保留最近幾秒的聲音（語音偵測確認開口會晚一點，句首才不會被切掉）


def wake_dir() -> Path:
    return MODELS / "wake"


def kws_dir() -> Path:
    return wake_dir() / config.KWS_DIR


class KeywordError(ValueError):
    pass


_SPLIT = re.compile(r"[、，,；;/\n]+")
_PART = re.compile(r"[A-Za-z']+|[㐀-鿿]+")


def split_words(text: str) -> list[str]:
    """設定頁輸入的喚醒詞，用「、」或逗號隔開可以設多個。"""
    return [w.strip() for w in _SPLIT.split(text) if w.strip()]


class Lexicon:
    """把喚醒詞換成模型認得的音：中文用拼音（聲母＋帶聲調的韻母），英文查模型附的發音字典。"""

    def __init__(self, folder: Path):
        with open(folder / "tokens.txt", encoding="utf-8") as f:
            self.tokens = {line.split()[0] for line in f if line.strip()}
        self.en_file = folder / "en.phone"
        self._en = None

    def _english(self, word: str):
        if self._en is None:
            self._en = {}
            if self.en_file.exists():
                with open(self.en_file, encoding="utf-8") as f:
                    for line in f:
                        parts = line.split()
                        if len(parts) > 1 and parts[0] not in self._en:
                            self._en[parts[0]] = parts[1:]
        return self._en.get(word.upper())

    def encode(self, word: str) -> list[str]:
        from pypinyin import pinyin
        from pypinyin.contrib.tone_convert import to_finals_tone, to_initials

        text = to_simplified(word)               # 拼音的詞庫以簡體為主，多音字判斷較準
        if _PART.sub("", text).strip():
            raise KeywordError(f"「{word}」只能包含中文字或英文字母")
        tokens, size = [], 0
        for part in _PART.findall(text):
            if part[0].isascii():
                phones = self._english(part)
                if not phones:
                    raise KeywordError(f"「{part}」不在英文發音字典裡，請換個說法")
                tokens += phones
                size += 2
                continue
            for syllable in (p[0] for p in pinyin(part)):
                initial, final = to_initials(syllable, strict=False), to_finals_tone(syllable, strict=False)
                tokens += [t for t in (initial, final) if t] or [syllable]
                size += 1
        if size < 3:
            raise KeywordError(f"「{word}」太短容易誤觸，請用三個字以上")
        unknown = [t for t in tokens if t not in self.tokens]
        if unknown:
            raise KeywordError(f"「{word}」有模型不認得的音：{' '.join(unknown)}")
        return tokens



def build_targets(lexicon: Lexicon, entries) -> tuple[list[str], list[dict], dict]:
    """把各使用者的喚醒詞整理成偵測用的資料。

    entries：[(使用者編號, 喚醒詞文字, 聲紋或 None)]
    回傳 (關鍵詞檔的每一行, 比對對象, {使用者編號: 錯誤訊息})。
    發音相同的喚醒詞（例如兩個人都用「小賈維斯」）合併成同一個關鍵詞 k0、k1…，
    聽到之後再看哪些使用者用這個詞、比對聲紋決定是誰。
    """
    index, lines, targets, errors = {}, [], [], {}
    for slot, text, voice in entries:
        words = split_words(text)
        if not words:
            errors[slot] = "沒有設定喚醒詞"
            continue
        try:
            encoded = [(w, lexicon.encode(w)) for w in words]
        except KeywordError as e:
            errors[slot] = str(e)
            continue
        keys = {}
        for word, tokens in encoded:
            sound = " ".join(tokens)
            if sound not in index:
                index[sound] = f"k{len(index)}"
                lines.append(f"{sound} @{index[sound]}")
            keys[index[sound]] = word
        targets.append({"slot": slot, "keys": keys, "voice": voice})
    return lines, targets, errors


def trim(audio: np.ndarray, frame: int = 320) -> np.ndarray:
    """去掉頭尾的安靜部分（以 20 毫秒為單位，比最大音量小 20 dB 以上視為安靜）。"""
    n = len(audio) // frame
    if n == 0:
        return audio
    rms = np.sqrt((audio[:n * frame].reshape(n, frame) ** 2).mean(axis=1))
    loud = np.where(rms > max(rms.max() * 0.1, 0.003))[0]
    if len(loud) == 0:
        return audio
    return audio[max(0, loud[0] - 3) * frame:(loud[-1] + 4) * frame]


def consistency(embeddings: list) -> float:
    """幾次錄音之間彼此最不像的那一對的相似度。太低代表其中一次錄到別的聲音。"""
    return min(float(a @ b) for i, a in enumerate(embeddings) for b in embeddings[i + 1:])


class WakeWorker(QThread):
    ready = Signal()
    failed = Signal(str)
    woke = Signal(int, str, float)  # (使用者編號, 關鍵詞代號, 聲紋相似度；沒有比對時為 -1)
    rejected = Signal(str, float)   # 聽到喚醒詞但聲紋都不符：(關鍵詞代號, 最接近的相似度)
    level = Signal(float)           # 指令與錄聲紋時的音量（給波形用）
    command = Signal(object)        # 一句指令的聲音（16kHz float32）
    no_command = Signal()           # 喚醒後沒有說話
    speech = Signal()               # 聽指令時開始說話了（跟續對話用：從「我在這裡」切到「我在聽」）
    partial = Signal(object)        # 聽指令時每秒送出目前錄到的聲音（即時字幕用）
    enrolled = Signal(object)       # 錄聲紋時每聽到一次喚醒詞：那段聲音的聲紋（np.ndarray）

    IDLE, LISTEN, COMMAND, ENROLL = "idle", "listen", "command", "enroll"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.queue = queue.Queue(maxsize=300)
        self.mode = self.IDLE           # 背景執行緒目前所在的狀態
        self.target = self.IDLE         # 最新要求的狀態（主執行緒顯示用，不必等背景執行緒切換）
        self.keywords = []              # build_targets() 的關鍵詞
        self.targets = []               # build_targets() 的比對對象
        self.sensitivity = 4
        self.kws = None
        self.voice_threshold = 0.5
        self.ignore = False             # 暫時不理會喚醒詞（按住說話中）
        self.guard = False              # 喇叭正在出聲：只接受聲紋比對通過的，免得 AI 唸到喚醒詞把自己叫醒
        self.mute_until = 0.0           # time.monotonic() 在這之前也照 guard 處理（喇叭剛停）
        self.lexicon = None
        self.command_wait = COMMAND_WAIT
        self.partials = False           # 要不要發出 partial（JOBS 介面的即時字幕）
        self.keywords_path = None       # 雲端多人版：每個 Session 自己的關鍵詞檔（不給就寫在模型資料夾）
        self._want = None
        self._reload = False
        self._stopping = False

    # ── 給主執行緒呼叫 ───────────────────────────────────────────────
    def feed(self, samples: np.ndarray):
        if self.mode != self.IDLE or self.target != self.IDLE:
            try:
                self.queue.put_nowait(samples)
            except queue.Full:      # 處理不及（電腦太忙）：丟掉這一小段
                pass

    def set_mode(self, mode: str, wait: float | None = None):
        """wait：進入聽指令（COMMAND）時，幾秒內沒開口就放棄（預設 COMMAND_WAIT；跟續對話會給長一點）。"""
        self.target = mode
        self.command_wait = wait or COMMAND_WAIT
        self._want = mode
        self._nudge()

    def set_targets(self, keywords: list[str], targets: list[dict], sensitivity: int):
        """換喚醒詞、聲紋或靈敏度。關鍵詞或靈敏度有變才需要重建偵測。"""
        self.targets = targets
        if keywords != self.keywords or sensitivity != self.sensitivity:
            self.keywords, self.sensitivity = keywords, sensitivity
            self._reload = True
            self._nudge()

    def _nudge(self):
        """叫醒正在等聲音的背景執行緒，讓設定立刻生效。"""
        try:
            self.queue.put_nowait(_NUDGE)
        except queue.Full:
            pass

    def shutdown(self):
        self._stopping = True
        self.queue.put(None)

    # ── 背景執行緒 ──────────────────────────────────────────────────
    def _spotter(self):
        """依目前的喚醒詞與靈敏度重建關鍵詞偵測（門檻與搜尋寬度只能在建立時指定）。"""
        import sherpa_onnx
        self.kws = None
        if not self.keywords:
            return
        tag = config.KWS_MODEL
        paths, threshold = SENSITIVITY[self.sensitivity]
        keywords_file = Path(self.keywords_path or "keywords.txt")
        with inside(kws_dir()):
            keywords_file.write_text("\n".join(self.keywords) + "\n", "utf-8")
            self.kws = sherpa_onnx.KeywordSpotter(
                tokens="tokens.txt", encoder=f"encoder-{tag}.int8.onnx", decoder=f"decoder-{tag}.onnx",
                joiner=f"joiner-{tag}.int8.onnx", keywords_file=str(keywords_file), num_threads=1,
                max_active_paths=paths, keywords_threshold=threshold, keywords_score=1.0, num_trailing_blanks=1)

    def _load(self):
        import sherpa_onnx
        self.lexicon = Lexicon(kws_dir())
        with inside(wake_dir()):
            self.speaker = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=Path(config.SPEAKER_FILE[1]).name, num_threads=2))
            cfg = sherpa_onnx.VadModelConfig()
            cfg.silero_vad.model = Path(config.VAD_FILE[1]).name
            cfg.silero_vad.threshold = 0.5
            cfg.silero_vad.min_silence_duration = 0.6     # 停頓這麼久就當作說完了
            cfg.silero_vad.min_speech_duration = 0.2
            cfg.sample_rate = RATE
            self.vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=30)

    def embed(self, audio: np.ndarray) -> np.ndarray:
        s = self.speaker.create_stream()
        s.accept_waveform(RATE, audio)
        s.input_finished()
        e = np.asarray(self.speaker.compute(s), np.float32)
        return e / max(float(np.linalg.norm(e)), 1e-9)

    def run(self):
        try:
            self._load()
        except Exception as e:
            self.failed.emit(f"喚醒詞模型載入失敗：{e}")
            return
        self.ready.emit()
        mode, streams, ring, ring_len = self.IDLE, [], deque(), 0
        command, heard, started, begin, quiet_until, next_partial = [], 0, False, 0, 0, 0

        def enter(new):
            nonlocal mode, streams, ring_len, command, heard, started, begin, quiet_until, next_partial
            mode = self.mode = new
            if self._want is None:
                self.target = new
            streams = []
            if new in (self.LISTEN, self.ENROLL) and self.kws is not None:
                # 串流模型對喚醒詞落在哪個處理區塊的位置有點敏感（實測每 1.6 秒有一小段位置會漏掉），
                # 所以開兩條錯開半個週期的偵測，任一條聽到就算。
                streams = [self.kws.create_stream(), self.kws.create_stream()]
                streams[1].accept_waveform(RATE, np.zeros(int(PHASE_SHIFT * RATE), np.float32))
            ring.clear()
            ring_len = 0
            command, heard, started, quiet_until = [], 0, False, 0
            self.vad.reset()
            while not self.queue.empty() and new == self.IDLE:
                self.queue.get_nowait()

        while not self._stopping:
            if self._want is not None:
                want, self._want = self._want, None
                enter(want)
            if self._reload:
                self._reload = False
                try:
                    self._spotter()
                except Exception as e:
                    self.failed.emit(f"喚醒詞設定失敗：{e}")
                if mode in (self.LISTEN, self.ENROLL):
                    enter(mode)
            try:
                chunk = self.queue.get(timeout=0.25)
            except queue.Empty:
                continue
            if chunk is None:
                break
            if chunk is _NUDGE or mode == self.IDLE:
                continue

            if mode == self.COMMAND:
                command.append(chunk)
                heard += len(chunk)
                self.level.emit(float(np.sqrt(np.mean(chunk * chunk))))
                self.vad.accept_waveform(chunk)
                while not self.vad.empty():
                    self.vad.pop()
                speaking = self.vad.is_speech_detected()
                if started and (not speaking or heard - begin > COMMAND_MAX * RATE):     # 說完了（或說太久）
                    self.command.emit(np.concatenate(command))
                    enter(self.LISTEN)
                elif speaking and not started:
                    started, begin = True, heard
                    next_partial = heard + RATE
                    self.speech.emit()
                elif speaking and self.partials and heard >= next_partial:
                    next_partial = heard + RATE
                    self.partial.emit(np.concatenate(command))
                elif not started and heard > self.command_wait * RATE:
                    self.no_command.emit()
                    enter(self.LISTEN)
                elif not started:
                    # 還沒開口：丟掉較早的靜音（免喚醒時間可以等很久，不能把整段靜音當成一句話送去辨識）
                    while len(command) > 1 and sum(map(len, command[1:])) >= COMMAND_PREROLL * RATE:
                        command.pop(0)
                continue

            # 聆聽／錄聲紋：送進關鍵詞偵測
            ring.append(chunk)
            ring_len += len(chunk)
            heard += len(chunk)
            while ring_len - len(ring[0]) >= RING_SECONDS * RATE:
                ring_len -= len(ring.popleft())
            if mode == self.ENROLL:
                self.level.emit(float(np.sqrt(np.mean(chunk * chunk))))
            word = ""
            for stream in streams:
                stream.accept_waveform(RATE, chunk)
                while self.kws.is_ready(stream):
                    self.kws.decode_stream(stream)
                    found = self.kws.get_result(stream)
                    if found:
                        self.kws.reset_stream(stream)
                        if heard >= quiet_until:     # 另一條剛聽到的是同一句，不重複算
                            word = found
                            quiet_until = heard + int(DEDUPE_SECONDS * RATE)
            if not word:
                continue
            if mode == self.ENROLL:
                self.enrolled.emit(self.embed(trim(np.concatenate(ring))))
                continue
            if self.ignore:
                continue
            found = self._identify(word, ring)
            if found is None:
                continue
            self.woke.emit(*found)
            enter(self.COMMAND)

    def _identify(self, key: str, ring) -> tuple | None:
        """聽到關鍵詞 key：決定是哪位使用者。回傳 (使用者編號, key, 相似度) 或 None（不理會）。"""
        candidates = [t for t in self.targets if key in t["keys"]]
        if not candidates:
            return None
        guarded = self.guard or time.monotonic() < self.mute_until
        voiced = [t for t in candidates if t["voice"] is not None]
        best, best_score = None, -1.0
        if voiced:
            embedding = self.embed(trim(np.concatenate(ring)))
            for t in voiced:
                score = float(t["voice"] @ embedding)
                if score > best_score:
                    best, best_score = t, score
        if best is not None and best_score >= self.voice_threshold:
            return best["slot"], key, best_score
        anyone = [t for t in candidates if t["voice"] is None]
        if anyone and not guarded:          # 沒錄聲紋的使用者：誰說都算
            return anyone[0]["slot"], key, -1.0
        if voiced and not guarded:          # 喇叭出聲時被擋下是正常的，不必提示
            self.rejected.emit(key, best_score)
        return None
