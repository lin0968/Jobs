"""主視窗：左側對話、右側「攝影機與裝置／記憶／使用者／設定」分頁。"""
import time
from datetime import datetime

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSlider, QStackedWidget, QTabWidget, QVBoxLayout, QWidget)

import config
from . import downloader, secret
from .audio import RATE, MicStream, Player, Recorder, to_wav
from .camera import Camera
from .chat_view import ChatView
from .engine import API_BACKENDS, BACKEND_NAMES, make_engine
from .enroll_dialog import EnrollDialog
from .paths import DATA
from .profiles import SLOTS, Profiles
from .search import WebSearch
from .skills import Skills, result_text
from .store import Memory, Settings
from .stt import WhisperEngine
from .talk_button import TalkButton
from .wake import WakeWorker, build_targets, split_words
from .workers import ChatWorker, Task, TtsWorker
from .zh import ensure_traditional, split_sentences

SENSITIVITY_NAMES = {1: "低", 2: "偏低", 3: "中", 4: "偏高", 5: "高"}

HISTORY_LIMIT = 24      # 送給模型的歷史訊息上限（則）
PREVIEW = (320, 240)


def _now_prompt() -> str:
    """模型自己沒有時鐘，不告訴它的話問日期只會亂猜。"""
    now = datetime.now()
    weekday = "一二三四五六日"[now.weekday()]
    return (f"\n\n現在的日期時間是 {now.year} 年 {now.month} 月 {now.day} 日星期{weekday} "
            f"{now:%H:%M}（24 小時制）。只有在使用者問到日期、星期或時間時才依此回答，平常不要主動報時。")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{config.APP_NAME}  v{config.APP_VERSION}")
        self.resize(1190, 790)
        self.skills_state = "檢查中"
        self.music_ducked = False           # 聽指令時先暫停了音樂，說完要接著播
        self._create_services()
        self.tts.speed = self.settings["speed"]
        self.slot = 0                               # 「使用者」分頁目前編輯的是第幾位
        self.slot_words = {}                        # 喚醒時用：{使用者編號: {關鍵詞代號: 喚醒詞}}
        self.history: list[dict] = []
        self.chat_worker = None
        self.tasks = set()                  # 執行中的背景工作（避免被回收）
        self.llm_state, self.stt_state, self.tts_state = "載入中", "載入中", "載入中"
        self.wake_state = "載入中"
        self.recording = self.transcribing = False
        self.listening = False              # 喚醒後正在聽指令
        self.enrolling = False              # 正在錄聲紋
        self.speaker = None                 # 最近一次喚醒的是哪位使用者
        self.turn_tool = None               # 這一輪執行的技能結果
        self.last_frame = 0.0

        self._build()
        self._profile_select(0)
        self._refresh_devices()
        self._refresh_memory()
        self._update_status()

        self.player.idle.connect(self._on_player_idle)
        self.mic.samples.connect(self.wake.feed)
        self.wake.ready.connect(self._on_wake_ready)
        self.wake.failed.connect(self._on_wake_failed)
        self.wake.woke.connect(self._on_woke)
        self.wake.rejected.connect(self._on_wake_rejected)
        self.wake.level.connect(self.talk.push_level)
        self.wake.command.connect(self._on_wake_command)
        self.wake.no_command.connect(self._on_no_command)
        self.camera.frame.connect(self._on_frame)
        self.camera.error.connect(lambda msg: self.statusBar().showMessage(f"攝影機錯誤：{msg}", 8000))
        self.tts.ready.connect(lambda: self._set_state("tts_state", "就緒"))
        self.tts.failed.connect(self._on_tts_failed)
        self.tts.audio.connect(self._on_tts_audio)
        if self.devices is not None:
            for signal in (self.devices.audioInputsChanged, self.devices.audioOutputsChanged,
                           self.devices.videoInputsChanged):
                signal.connect(self._refresh_devices)
        self._start_services()

    # ── 服務（雲端多人版 cloud/session.py 覆寫這兩個方法：改用共用的引擎與瀏覽器的麥克風、喇叭、相機）──
    def _create_services(self):
        self.settings, self.memory = Settings(), Memory()
        self.engine, self.whisper = make_engine(self.settings), WhisperEngine()     # 設定頁「模型來源」
        self.search = WebSearch()           # 背景網路搜尋（config.WEB_SEARCH 關閉時不會動作）
        self.skills = Skills()              # skills/ 底下的技能（例如播放 YouTube 音樂）
        self.recorder, self.player, self.camera = Recorder(self), Player(self), Camera(self)
        self.tts = TtsWorker(self)
        self.devices = QMediaDevices(self)
        self.mic, self.wake = MicStream(self), WakeWorker(self)     # 喚醒詞：持續收音＋背景偵測
        self.profiles = Profiles(self.settings)     # 五位使用者的名稱、資訊、喚醒詞、聲紋

    def _start_services(self):
        self.tts.start()
        self.wake.start()
        for error in self.skills.errors:
            self._log(error)
        self._run(self.skills.check, self._on_skills_checked, lambda m: self._log(f"技能檢查失敗：{m}"))
        self._run(self.engine.start, self._on_llm_ready, lambda m: self._on_engine_failed("llm_state", m))
        self._run(self.whisper.start, lambda _r: self._set_state("stt_state", "就緒"),
                  lambda m: self._on_engine_failed("stt_state", m))

    def _transcribe(self, wav: bytes, hint: str = "") -> str:
        """語音辨識（在背景執行緒呼叫）。JOBS 介面覆寫成會帶入喚醒詞。"""
        return self.whisper.transcribe(wav, hint)

    # ── 版面 ────────────────────────────────────────────────────────
    def _build(self):
        root = QWidget()
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(18, 8, 16, 4)
        outer.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel(config.APP_NAME)
        title.setObjectName("title")
        self.status = QLabel()
        self.status.setObjectName("status")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.status)
        left.addLayout(head)

        self.chat = ChatView(config.APP_NAME)
        left.addWidget(self.chat, 1)

        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("輸入訊息，按 Enter 送出")
        self.input.returnPressed.connect(self._send_typed)
        self.send_btn = QPushButton("送出")
        self.send_btn.setFixedWidth(78)
        self.send_btn.clicked.connect(self._send_typed)
        row.addWidget(self.input, 1)
        row.addWidget(self.send_btn)
        left.addLayout(row)

        row = QHBoxLayout()
        self.talk = TalkButton()
        self.recorder.level.connect(self.talk.push_level)     # 錄音時按鈕上的波形跟著音量跳動
        self.talk.pressed.connect(self._talk_down)
        self.talk.released.connect(self._talk_up)
        self.speak = QCheckBox("朗讀回覆")
        self.speak.setChecked(self.settings["speak"])
        self.speak.toggled.connect(self._on_speak_toggled)
        new = QPushButton("新對話")
        new.setFixedWidth(78)
        new.clicked.connect(self._new_chat)
        row.addWidget(self.talk, 1)
        row.addSpacing(6)
        row.addWidget(self.speak)
        row.addSpacing(6)
        row.addWidget(new)
        left.addLayout(row)
        outer.addLayout(left, 53)

        self.tabs = tabs = QTabWidget()
        tabs.addTab(self._devices_tab(), "攝影機與裝置")
        tabs.addTab(self._memory_tab(), "記憶")
        tabs.addTab(self._profiles_tab(), "使用者")
        tabs.addTab(self._settings_tab(), "設定")
        right = QVBoxLayout()
        right.setContentsMargins(0, 8, 0, 22)
        right.addWidget(tabs)
        outer.addLayout(right, 45)
        self.statusBar().showMessage("正在載入模型……")

    def _devices_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("tabPage")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        self.preview = QLabel("攝影機未開啟")
        self.preview.setObjectName("preview")
        self.preview.setFixedSize(*PREVIEW)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        self.cam_badge = QLabel()
        lay.addWidget(self.cam_badge, 0, Qt.AlignmentFlag.AlignHCenter)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        self.cam_box, self.mic_box, self.spk_box = QComboBox(), QComboBox(), QComboBox()
        self.cam_btn = QPushButton("開啟")
        self.cam_btn.setFixedWidth(80)
        self.cam_btn.clicked.connect(self._toggle_camera)
        test = QPushButton("測試")
        test.setFixedWidth(80)
        test.clicked.connect(self._test_speaker)
        grid.addWidget(QLabel("攝影機"), 0, 0)
        grid.addWidget(self.cam_box, 0, 1)
        grid.addWidget(self.cam_btn, 0, 2)
        grid.addWidget(QLabel("麥克風"), 1, 0)
        grid.addWidget(self.mic_box, 1, 1, 1, 2)
        grid.addWidget(QLabel("喇叭"), 2, 0)
        grid.addWidget(self.spk_box, 2, 1)
        grid.addWidget(test, 2, 2)
        lay.addLayout(grid)
        self.cam_box.activated.connect(self._on_camera_picked)
        self.mic_box.activated.connect(self._on_mic_picked)
        self.spk_box.activated.connect(self._on_speaker_picked)

        self.device_hint = QLabel()
        self.device_hint.setObjectName("hint")
        self.device_hint.setWordWrap(True)
        lay.addWidget(self.device_hint)
        rescan = QPushButton("重新搜尋裝置")
        rescan.clicked.connect(self._refresh_devices)
        lay.addWidget(rescan)
        lay.addStretch(1)
        self._set_camera_badge(False)
        return page

    def _memory_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("tabPage")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        hint = QLabel("這裡的內容每次對話都會告訴 AI。對話時說「記住……」也會自動加入。")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.memory_list = QListWidget()
        self.memory_list.setWordWrap(True)
        lay.addWidget(self.memory_list, 1)
        row = QHBoxLayout()
        self.memory_input = QLineEdit()
        self.memory_input.setPlaceholderText("例如：我叫小明，住在台中")
        self.memory_input.returnPressed.connect(self._add_memory)
        add = QPushButton("新增")
        add.clicked.connect(self._add_memory)
        row.addWidget(self.memory_input, 1)
        row.addWidget(add)
        lay.addLayout(row)
        remove = QPushButton("刪除選取的記憶")
        remove.clicked.connect(self._remove_memory)
        lay.addWidget(remove)
        return page

    @staticmethod
    def _section(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("section")
        return label

    @staticmethod
    def _hint(text: str = "") -> QLabel:
        label = QLabel(text)
        label.setObjectName("hint")
        label.setWordWrap(True)
        return label

    def _profiles_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("tabPage")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        lay.addWidget(self._hint(
            f"最多 {SLOTS} 位使用者。說出某位使用者的喚醒詞時，AI 會知道是誰在說話，並參考他的資訊。\n"
            "錄了聲紋的使用者只有本人說才會觸發；多人可以用同一個喚醒詞，靠聲紋分辨。"))
        self.profile_list = QListWidget()
        self.profile_list.currentRowChanged.connect(self._profile_select)
        lay.addWidget(self.profile_list)

        self.profile_title = self._section("")
        lay.addWidget(self.profile_title)
        self.p_enabled = QCheckBox("啟用這位使用者")
        self.p_enabled.toggled.connect(self._profile_enabled)
        lay.addWidget(self.p_enabled)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        self.p_name = QLineEdit()
        self.p_name.setPlaceholderText("例如：小明（AI 會這樣稱呼你）")
        self.p_name.editingFinished.connect(self._profile_save_text)
        self.p_words = QLineEdit()
        self.p_words.setPlaceholderText("例如：小賈維斯、Hey Jarvis（用「、」隔開可設多個）")
        self.p_words.returnPressed.connect(self._profile_apply_words)
        apply_words = QPushButton("套用")
        apply_words.clicked.connect(self._profile_apply_words)
        self.p_info = QPlainTextEdit()
        self.p_info.setPlaceholderText("觸發時會告訴 AI 的資訊，例如：住在台中，是工程師，喜歡簡短的回答，對花生過敏。")
        self.p_info.setFixedHeight(84)
        self.p_info.textChanged.connect(self._profile_save_text)
        grid.addWidget(QLabel("名稱"), 0, 0)
        grid.addWidget(self.p_name, 0, 1, 1, 2)
        grid.addWidget(QLabel("喚醒詞"), 1, 0)
        grid.addWidget(self.p_words, 1, 1)
        grid.addWidget(apply_words, 1, 2)
        grid.addWidget(QLabel("資訊"), 2, 0, Qt.AlignmentFlag.AlignTop)
        grid.addWidget(self.p_info, 2, 1, 1, 2)
        lay.addLayout(grid)
        self.p_voice = QLabel()
        self.p_voice.setWordWrap(True)
        lay.addWidget(self.p_voice)
        row = QHBoxLayout()
        self.enroll_btn = QPushButton("錄製聲紋")
        self.enroll_btn.clicked.connect(self._enroll)
        self.vp_delete = QPushButton("刪除聲紋")
        self.vp_delete.clicked.connect(self._delete_voiceprint)
        self.p_clear = QPushButton("清除這位使用者")
        self.p_clear.clicked.connect(self._profile_clear)
        row.addWidget(self.enroll_btn)
        row.addWidget(self.vp_delete)
        row.addStretch(1)
        row.addWidget(self.p_clear)
        lay.addLayout(row)
        self.wake_hint = self._hint()
        lay.addWidget(self.wake_hint)
        lay.addStretch(1)
        self._refresh_profile_list()
        self.profile_list.setCurrentRow(0)
        # 五列全部看得到，不必捲動（列高依字型與樣式表而定，實測約 43 像素）
        rows = self.profile_list.sizeHintForRow(0) * SLOTS + 2 * self.profile_list.frameWidth()
        self.profile_list.setFixedHeight(max(rows, SLOTS * 43 + 14) + 2)
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        return scroll

    def _settings_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("tabPage")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        lay.addWidget(QLabel("系統提示詞（AI 的人設與說話方式）"))
        self.prompt_edit = QPlainTextEdit(self.settings["system_prompt"])
        self.prompt_edit.setFixedHeight(110)
        lay.addWidget(self.prompt_edit)
        row = QHBoxLayout()
        apply_btn = QPushButton("套用提示詞")
        apply_btn.clicked.connect(self._apply_prompt)
        reset = QPushButton("恢復預設")
        reset.clicked.connect(self._reset_prompt)
        row.addWidget(apply_btn)
        row.addWidget(reset)
        row.addStretch(1)
        lay.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(QLabel("朗讀語速"))
        self.speed = QSlider(Qt.Orientation.Horizontal)
        self.speed.setRange(70, 150)
        self.speed.setValue(round(self.settings["speed"] * 100))
        self.speed_label = QLabel()
        self.speed_label.setFixedWidth(48)
        self.speed.valueChanged.connect(self._on_speed)
        row.addWidget(self.speed, 1)
        row.addWidget(self.speed_label)
        lay.addLayout(row)
        self._on_speed(self.speed.value())

        # ── 喚醒詞與聲紋（全體共用的設定；每位使用者的喚醒詞與聲紋在「使用者」分頁）──
        lay.addSpacing(4)
        lay.addWidget(self._section("喚醒詞與聲紋"))
        self.wake_check = QCheckBox("啟用喚醒詞（麥克風會持續聆聽，只在本機處理）")
        self.wake_check.setChecked(self.settings["wake"])
        self.wake_check.toggled.connect(self._on_wake_toggled)
        lay.addWidget(self.wake_check)
        row = QHBoxLayout()
        row.addWidget(QLabel("靈敏度"))
        self.sensitivity = QSlider(Qt.Orientation.Horizontal)
        self.sensitivity.setRange(1, 5)
        self.sensitivity.setPageStep(1)
        self.sensitivity.setValue(self.settings["wake_sensitivity"])
        self.sensitivity_label = QLabel()
        self.sensitivity_label.setFixedWidth(48)
        self.sensitivity.valueChanged.connect(self._on_sensitivity)
        row.addWidget(self.sensitivity, 1)
        row.addWidget(self.sensitivity_label)
        lay.addLayout(row)
        self.sensitivity_label.setText(SENSITIVITY_NAMES[self.sensitivity.value()])
        row = QHBoxLayout()
        row.addWidget(QLabel("聲紋嚴格度"))
        self.strictness = QSlider(Qt.Orientation.Horizontal)
        self.strictness.setRange(30, 80)
        self.strictness.setValue(round(self.settings["voice_threshold"] * 100))
        self.strictness_label = QLabel()
        self.strictness_label.setFixedWidth(48)
        self.strictness.valueChanged.connect(self._on_strictness)
        row.addWidget(self.strictness, 1)
        row.addWidget(self.strictness_label)
        lay.addLayout(row)
        self.strictness_label.setText(f"{self.strictness.value() / 100:.2f}")
        lay.addWidget(self._hint("每位使用者的喚醒詞、聲紋、名稱與資訊在「使用者」分頁設定。\n"
                                 "靈敏度：叫不醒就調高，沒說話卻常被叫醒就調低。"
                                 "聲紋嚴格度：越高越不容易被別人冒用，但本人也可能偶爾叫不醒；"
                                 "每次喚醒或被擋下時，狀態列會顯示相似度，可依此調整。"))

        lay.addSpacing(4)
        self._model_source_section(lay)

        self.info = QLabel()
        self.info.setObjectName("info")
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addSpacing(6)
        lay.addWidget(self.info)
        lay.addStretch(1)
        scroll = QScrollArea()          # 項目多，視窗矮時可以捲動
        scroll.setObjectName("pageScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        return scroll

    # ── 模型來源：本機 llama.cpp／OpenAI 相容 API／Claude API ─────────────
    SOURCES = [("local", "本機模型（llama.cpp，不連網）"), ("openai", "OpenAI 相容 API"), ("claude", "Claude API")]
    EFFORTS = [("low", "快（建議語音對話）"), ("medium", "平衡"), ("high", "仔細（較慢）")]

    def _model_source_section(self, lay: QVBoxLayout):
        s = self.settings
        lay.addWidget(self._section("模型來源"))
        row = QHBoxLayout()
        row.addWidget(QLabel("來源"))
        self.src_box = QComboBox()
        for key, text in self.SOURCES:
            self.src_box.addItem(text, key)
        row.addWidget(self.src_box, 1)
        lay.addLayout(row)

        self.src_stack = QStackedWidget()
        # 本機模型
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.addWidget(QLabel("模型"), 0, 0)
        self.local_box = QComboBox()
        grid.addWidget(self.local_box, 0, 1)
        grid.addWidget(QLabel("推論後端"), 1, 0)
        self.backend_box = QComboBox()
        self.backend_box.addItem("自動（有顯示卡就用顯示卡）", "auto")
        self.backend_box.addItem("只用 CPU", "cpu")
        self.backend_box.setCurrentIndex(max(0, self.backend_box.findData(s["backend"])))
        grid.addWidget(self.backend_box, 1, 1)
        grid.setColumnStretch(1, 1)
        self.src_stack.addWidget(page)
        # OpenAI 相容 API
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        self.oa_base = QLineEdit(s["openai_base"])
        self.oa_base.setPlaceholderText("例如 https://api.openai.com/v1 或 http://127.0.0.1:1234/v1")
        self.oa_model = QLineEdit(s["openai_model"])
        self.oa_model.setPlaceholderText("模型名稱，例如 gpt-5-mini")
        self.oa_key = QLineEdit()
        self.oa_key.setEchoMode(QLineEdit.EchoMode.Password)
        for i, (name, w) in enumerate((("網址", self.oa_base), ("模型", self.oa_model), ("金鑰", self.oa_key))):
            grid.addWidget(QLabel(name), i, 0)
            grid.addWidget(w, i, 1)
        grid.setColumnStretch(1, 1)
        self.src_stack.addWidget(page)
        # Claude API
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        self.cl_model = QComboBox()
        self.cl_model.setEditable(True)         # 之後出新模型也能直接輸入模型代號
        for key, text in config.CLAUDE_MODELS:
            self.cl_model.addItem(text, key)
        i = self.cl_model.findData(s["claude_model"])
        if i >= 0:
            self.cl_model.setCurrentIndex(i)
        else:
            self.cl_model.setEditText(s["claude_model"])
        self.cl_effort = QComboBox()
        for key, text in self.EFFORTS:
            self.cl_effort.addItem(text, key)
        self.cl_effort.setCurrentIndex(max(0, self.cl_effort.findData(s["claude_effort"])))
        self.cl_key = QLineEdit()
        self.cl_key.setEchoMode(QLineEdit.EchoMode.Password)
        for i, (name, w) in enumerate((("模型", self.cl_model), ("思考程度", self.cl_effort), ("金鑰", self.cl_key))):
            grid.addWidget(QLabel(name), i, 0)
            grid.addWidget(w, i, 1)
        grid.setColumnStretch(1, 1)
        self.src_stack.addWidget(page)
        lay.addWidget(self.src_stack)

        row = QHBoxLayout()
        self.src_apply = QPushButton("套用")
        self.src_apply.clicked.connect(self._apply_model_source)
        row.addWidget(self.src_apply)
        row.addStretch(1)
        lay.addLayout(row)
        self.src_hint = self._hint()
        lay.addWidget(self.src_hint)

        self.src_box.currentIndexChanged.connect(self._on_source_changed)
        self.src_box.setCurrentIndex(max(0, self.src_box.findData(s["llm_source"])))
        self._refresh_model_source()

    def _refresh_model_source(self):
        """更新本機模型清單（有沒有下載）與金鑰欄位的提示。"""
        current = self.local_box.currentData() or self.settings["local_model"]
        self.local_box.clear()
        for key in config.LOCAL_ORDER:
            m = config.MODELS[key]
            self.local_box.addItem(m["label"] + ("" if downloader.llm_present(key) else "（未下載，套用時下載）"), key)
        self.local_box.setCurrentIndex(max(0, self.local_box.findData(current)))
        import os
        for box, name, env in ((self.oa_key, "openai_key", "OPENAI_API_KEY"), (self.cl_key, "claude_key", "ANTHROPIC_API_KEY")):
            if secret.get(name):
                box.setPlaceholderText("已儲存（要更換才需要重新輸入）")
            elif os.environ.get(env):
                box.setPlaceholderText(f"使用環境變數 {env}")
            else:
                box.setPlaceholderText("貼上 API 金鑰" + ("（本機伺服器可留空）" if name == "openai_key" else ""))
        self._on_source_changed()

    def _on_source_changed(self, *_):
        source = self.src_box.currentData()
        self.src_stack.setCurrentIndex(self.src_box.currentIndex())
        if source == "local":
            self.src_hint.setText("全部在這台電腦上運算，不連網。沒有獨立顯示卡（只用 CPU）時建議用 2B，0.8B 更快但比較笨。")
        else:
            self.src_hint.setText("使用雲端 API 時，對話內容、記憶、使用者名稱與資訊、攝影機畫面會傳給該服務商，並依用量計費；"
                                  "喚醒詞、聲紋、語音辨識與朗讀仍在本機處理。金鑰經 Windows 加密後存在這台電腦。")

    def _model_busy(self) -> bool:
        """正在用模型（回答中）。JOBS 介面另外檢查背景工作（研究報告）。"""
        return self.chat_worker is not None

    def _show_settings_window(self):
        """把這個視窗叫到前面（JOBS 介面覆寫成打開設定視窗）。"""
        self.show()
        self.raise_()
        self.activateWindow()

    def _apply_model_source(self):
        if self._model_busy():
            self.statusBar().showMessage("AI 正在回答或執行工作，完成後再切換模型。", 6000)
            return
        s, source = self.settings, self.src_box.currentData()
        if source == "local":
            model = self.local_box.currentData()
            items = downloader.missing(model)
            if items:
                from .setup_dialog import SetupDialog
                if not SetupDialog(items, parent=self).exec():
                    return
            s["local_model"], s["backend"] = model, self.backend_box.currentData()
        elif source == "openai":
            base, model = self.oa_base.text().strip().rstrip("/"), self.oa_model.text().strip()
            if not base or not model:
                QMessageBox.warning(self, config.APP_NAME, "請填 API 網址和模型名稱。")
                return
            s["openai_base"], s["openai_model"] = base, model
            if self.oa_key.text().strip():
                secret.put("openai_key", self.oa_key.text())
        else:
            model = self.cl_model.currentText().strip()
            i = self.cl_model.findText(model)
            if i >= 0:
                model = self.cl_model.itemData(i) or model     # 選單項目顯示的是說明文字，取它的模型代號
            if not model:
                QMessageBox.warning(self, config.APP_NAME, "請選擇或輸入 Claude 模型。")
                return
            s["claude_model"], s["claude_effort"] = model, self.cl_effort.currentData()
            if self.cl_key.text().strip():
                secret.put("claude_key", self.cl_key.text())
        self.oa_key.clear()
        self.cl_key.clear()
        s["llm_source"] = source
        self._refresh_model_source()
        self._switch_engine()

    def _switch_engine(self):
        """停掉目前的模型，換成設定裡的新來源（在背景啟動，期間顯示「載入中」）。"""
        old, new = self.engine, make_engine(self.settings)
        self.engine = new
        self._set_state("llm_state", "載入中")
        self.statusBar().showMessage(f"正在切換到 {new.label}……")

        def swap():
            old.stop()
            new.start()
        self._run(swap, self._on_llm_ready, lambda m: self._on_engine_failed("llm_state", m))

    # ── 狀態顯示 ────────────────────────────────────────────────────
    def _run(self, fn, ok, failed, *args):
        task = Task(fn, *args, parent=self)
        task.ok.connect(ok)
        task.failed.connect(failed)
        task.finished.connect(lambda: self.tasks.discard(task))
        self.tasks.add(task)
        task.start()

    def _set_state(self, name: str, value: str):
        setattr(self, name, value)
        self._update_status()

    def _voice_status(self) -> str:
        if self.recording:
            return "錄音中"
        if self.listening:
            return "聆聽中"
        if self.transcribing:
            return "辨識中"
        if self.player.playing:
            return "朗讀中"
        states = (self.stt_state, self.tts_state)
        if "失敗" in states:
            return "無法使用"
        if "載入中" in states:
            return "載入中"
        return "等待喚醒" if self._wake_listening() else "就緒"

    def _wake_listening(self) -> bool:
        return self.wake.target in (WakeWorker.LISTEN, WakeWorker.COMMAND) and self.mic.active

    def _update_status(self):
        label = self.engine.label
        model = label if self.llm_state == "就緒" else f"{label}（{self.llm_state}）"
        self.status.setText("    |    ".join([
            f"模型：{model}", f"攝影機：{'開啟' if self.camera.active else '關閉'}",
            f"語音：{self._voice_status()}", f"記憶：{len(self.memory.items)} 筆"]))
        busy = self.chat_worker is not None
        self.send_btn.setEnabled(self.llm_state == "就緒" and not busy)
        self.talk.setEnabled(self.stt_state == "就緒" and self.mic_box.count() > 0
                             and (self.recording or (self.llm_state == "就緒" and not self.transcribing)))
        if self.engine.backend in API_BACKENDS:
            where = f"來源：{BACKEND_NAMES[self.engine.backend]}（雲端，依用量計費）\n"
        else:
            spec = "關閉" if self.engine.spec_type == "none" else f"{self.engine.spec_type}（預測 {self.engine.n_max} 個）"
            backend = {"cuda": f"CUDA（{self.engine.device}）", "vulkan": f"Vulkan（{self.engine.device}）",
                       "cpu": "CPU"}.get(self.engine.backend, "—")
            where = f"投機解碼：{spec}\n推論後端：{backend}\n"
        if hasattr(self, "src_apply"):
            self.src_apply.setEnabled(self.llm_state != "載入中")     # 載入中不能再切換，免得兩個引擎同時啟動
        skills = "、".join(s.title + ("" if s.problem is None else "（無法使用）") for s in self.skills.items)
        self.info.setText(f"模型：{label}\n{where}"
                          f"語音辨識：whisper small（{self.stt_state}）\n朗讀：MeloTTS（{self.tts_state}）\n"
                          f"喚醒詞與聲紋：sherpa-onnx（{self.wake_state}）\n"
                          f"技能：{skills or '沒有'}（{self.skills_state}）")
        self._maybe_resume_music()
        self.wake.ignore = self.recording           # 按住說話時不理會喚醒詞
        self.wake.guard = self.player.playing       # 喇叭出聲時只認聲紋，免得 AI 唸到喚醒詞把自己叫醒
        ready = self.wake_state == "就緒"
        self.wake_check.setEnabled(ready)
        has_words = bool(split_words(self.profiles.items[self.slot]["wake_words"]))
        self.enroll_btn.setEnabled(ready and has_words and self.mic_box.count() > 0 and not self.enrolling)

    def _on_llm_ready(self, _result):
        self._set_state("llm_state", "就緒")
        if self.engine.backend in API_BACKENDS:
            self.statusBar().showMessage(f"已連上 {BACKEND_NAMES[self.engine.backend]}（{self.engine.model}）。")
            return
        used = {"cuda": "CUDA 顯示卡", "vulkan": "Vulkan 顯示卡"}.get(self.engine.backend, "CPU")
        self.statusBar().showMessage(f"{self.engine.label} 已載入，使用 {used}。")

    def _log(self, message: str):
        """把錯誤記到 data/app.log，方便在別台電腦上查問題。"""
        try:
            with open(DATA / "app.log", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {message.strip()}\n")
        except OSError:
            pass

    def _on_engine_failed(self, name: str, message: str):
        self._log(message)
        self._set_state(name, "失敗")
        self.statusBar().showMessage(message.strip().splitlines()[0] + "（詳見 data 資料夾的 app.log）")
        if name == "llm_state" and self.engine.backend in API_BACKENDS and hasattr(self, "src_box"):
            # 雲端 API 連不上（多半是還沒填金鑰）：直接打開設定頁讓使用者處理（JOBS 介面平常隱藏這個視窗）
            self.tabs.setCurrentIndex(self.tabs.count() - 1)
            self._show_settings_window()

    # ── 對話 ────────────────────────────────────────────────────────
    def _send_typed(self):
        text = self.input.text().strip()
        if text and self._send(text):
            self.input.clear()

    def _send(self, text: str, speaker: int | None = None) -> bool:
        """送出一則訊息。speaker：用喚醒詞觸發時是哪位使用者（會把他的名稱與資訊告訴模型）。"""
        if self.llm_state != "就緒" or self.chat_worker is not None:
            return False
        self._stop_speaking()
        name = self.profiles.items[speaker]["name"].strip() if speaker is not None else ""
        if self.memory.capture(text, who=name):
            self._refresh_memory()
        self.chat.add_user(text, name or None)
        said = f"{name}：{text}" if name else text      # 多人輪流說話時，模型才分得出誰說了什麼
        image = self.camera.data_url() if self.camera.active else None
        content = [{"type": "text", "text": said}, {"type": "image_url", "image_url": {"url": image}}] if image else said
        system = self.settings["system_prompt"] + self.memory.prompt()
        if image:
            system += "\n\n使用者的攝影機已開啟，訊息附上的圖片就是你現在看到的畫面。"
        if speaker is not None:
            system += self.profiles.prompt(speaker)
        system += _now_prompt()     # 放最後：前面不變的部分可以沿用模型的快取
        messages = ([{"role": "system", "content": system}] + self.history[-HISTORY_LIMIT:]
                    + [{"role": "user", "content": content}])
        self.history.append({"role": "user", "content": said})   # 歷史只留文字
        self.bubble = self.chat.add_ai("……")
        self.reply = self.unspoken = ""
        self.turn_tool = None               # 這次有執行技能的話，結束後狀態列顯示它的結果
        self.chat_worker = ChatWorker(self.engine, messages, self.search, text, self, skills=self.skills)
        self.chat_worker.tool.connect(self._on_tool)
        self.chat_worker.text.connect(self._on_text)
        self.chat_worker.done.connect(self._on_done)
        self.chat_worker.failed.connect(self._on_chat_failed)
        self.chat_worker.finished.connect(self._on_chat_finished)
        self.chat_worker.start()
        self._update_status()
        return True

    def _on_text(self, piece: str):
        if config.FORCE_TRADITIONAL:
            piece = ensure_traditional(piece)     # 模型偶爾會冒出簡體字
        self.reply += piece
        self.bubble.set_text(self.reply)
        if self.speak.isChecked() and self.tts_state == "就緒":
            sentences, self.unspoken = split_sentences(self.unspoken + piece)
            for s in sentences:
                self.tts.say(s)

    def _on_done(self, timings: dict):
        if self.speak.isChecked() and self.tts_state == "就緒":
            self.tts.say(self.unspoken)
        self.unspoken = ""
        self.history.append({"role": "assistant", "content": self.reply})
        parts = [self.engine.label, BACKEND_NAMES.get(self.engine.backend, "CPU")]
        if timings.get("predicted_n"):
            parts.append(f"{timings['predicted_n']} token，{timings.get('predicted_per_second', 0):.1f} token/秒")
        if timings.get("draft_n"):
            parts.append(f"投機解碼接受率 {100 * timings.get('draft_n_accepted', 0) / timings['draft_n']:.0f}%")
        if self.turn_tool:                  # 執行了技能：顯示結果（例如正在播放哪首歌）比速度統計有用
            self.statusBar().showMessage(self.turn_tool, 15000)
            return
        self.statusBar().showMessage("    |    ".join(parts))

    # ── 技能 ────────────────────────────────────────────────────────
    def _on_skills_checked(self, problems: list):
        for p in problems:
            self._log(f"技能無法使用：{p}")
        self._set_state("skills_state", "就緒")

    def _on_tool(self, title: str, result):
        result = result_text(result)
        self.turn_tool = f"{title}：{result}" if result else None
        if result:
            self.statusBar().showMessage(self.turn_tool, 10000)
        else:
            self.statusBar().showMessage(f"{title}：執行中……")

    def _maybe_resume_music(self, now: bool = False):
        """聽指令前暫停的音樂：等指令處理完、AI 也講完話，再接著播。"""
        if not self.music_ducked:
            return
        if (self.listening or self.recording or self.transcribing or self.chat_worker is not None
                or self.player.playing):
            return
        if not now:     # 回覆剛結束時朗讀可能還沒開始，等一下再確認一次
            QTimer.singleShot(1500, lambda: self._maybe_resume_music(True))
            return
        self.music_ducked = False
        self.skills.each("resume", "wake")

    def _duck_music(self):
        """要聽使用者說話了：先暫停正在播的音樂（不然歌聲會被當成還在說話）。"""
        if any(self.skills.each("pause", "wake")):
            self.music_ducked = True

    def _on_chat_failed(self, message: str):
        self._log(f"對話失敗：{message}")
        self.bubble.set_text((self.reply + "\n" if self.reply else "") + f"（發生錯誤：{message}）")
        if self.history and self.history[-1]["role"] == "user":
            self.history.pop()

    def _on_chat_finished(self):
        self.chat_worker = None
        self._update_status()

    def _cancel_chat(self):
        if self.chat_worker is not None:
            for signal in (self.chat_worker.text, self.chat_worker.done, self.chat_worker.failed):
                signal.disconnect()
            self.chat_worker.cancel()
            self.chat_worker.wait(3000)
            if self.reply:
                self.history.append({"role": "assistant", "content": self.reply})
            elif self.history and self.history[-1]["role"] == "user":
                self.history.pop()
            self.chat_worker = None

    def _new_chat(self):
        self._cancel_chat()
        self._stop_speaking()
        self.history.clear()
        self.chat.clear()
        self.statusBar().showMessage("已開始新對話。")
        self._update_status()

    # ── 語音 ────────────────────────────────────────────────────────
    def _stop_speaking(self):
        self.tts.cancel()
        self.player.stop()
        self._update_status()

    def _on_speak_toggled(self, on: bool):
        self.settings["speak"] = on
        if not on:
            self._stop_speaking()

    def _on_tts_audio(self, samples, rate: int, rnd: int, text: str = ""):
        if rnd == self.tts.round and self.speak.isChecked():
            self.player.play(samples, rate, text)       # text：開始播這段時 Player 會發出 started(text)，給字幕用
            self._update_status()

    def _on_tts_failed(self, message: str):
        self._log(message)
        if self.tts_state != "就緒":
            self.tts_state = "失敗"
        self.statusBar().showMessage(message, 8000)
        self._update_status()

    def _talk_down(self):
        device = self.mic_box.currentData()
        if device is None or self.recording:
            return
        if self.listening:                  # 喚醒後正在聽：改成按住說話
            self.wake.set_mode(WakeWorker.LISTEN)
            self.listening = False
            self.talk.set_recording(False)
        self._stop_speaking()
        if not self.recorder.start(device):
            self.statusBar().showMessage("無法開啟麥克風，請確認裝置或 Windows 的麥克風隱私權設定。", 8000)
            return
        self.recording = True
        self._duck_music()
        self.talk.set_recording(True)
        self._update_status()

    def _talk_up(self):
        if not self.recording:
            return
        samples = self.recorder.stop()
        self.recording = False
        self.talk.set_recording(False)
        if len(samples) < RATE * 0.3 or float(np.sqrt(np.mean(samples ** 2))) < 0.002:
            self.statusBar().showMessage("沒有聽到聲音，請按住按鈕再說話。", 5000)
            self._update_status()
            return
        self.transcribing = True
        self._update_status()
        self._run(self._transcribe, self._on_transcribed, self._on_transcribe_failed, to_wav(samples),
                  self.skills.speech_hint())

    def _on_transcribed(self, text: str, speaker: int | None = None):
        self.transcribing = False
        self._update_status()
        if not text:
            self.statusBar().showMessage("沒有辨識出文字。", 5000)
        elif not self._send(text, speaker):
            self.input.setText(text)      # 模型正忙：先放進輸入框

    def _on_transcribe_failed(self, message: str):
        self._log(f"語音辨識失敗：{message}")
        self.transcribing = False
        self.statusBar().showMessage(f"語音辨識失敗：{message}", 8000)
        self._update_status()

    def _test_speaker(self):
        t = np.arange(int(44100 * 0.5)) / 44100
        tone = 0.25 * np.sin(2 * np.pi * 660 * t) * np.minimum(1, np.minimum(t, 0.5 - t) * 40)
        self.player.play(tone.astype(np.float32), 44100)

    def _on_player_idle(self):
        self.wake.mute_until = time.monotonic() + 1.2   # 喇叭剛停時偵測可能還在處理最後一段聲音，多等一下
        self._update_status()

    # ── 喚醒詞與聲紋 ────────────────────────────────────────────────
    def _chime(self):
        """喚醒提示音：兩個短音「叮咚」往上。"""
        rate, parts = 44100, []
        for freq in (660, 990):
            t = np.arange(int(rate * 0.09)) / rate
            parts.append(0.22 * np.sin(2 * np.pi * freq * t) * np.minimum(1, np.minimum(t, 0.09 - t) * 120))
        self.player.play(np.concatenate(parts).astype(np.float32), rate)

    def _on_wake_ready(self):
        self.wake_state = "就緒"
        self._wake_refresh()
        self._wake_setup()

    def _on_wake_failed(self, message: str):
        self._log(message)
        self.wake_state = "失敗"
        self.wake_hint.setText(message)
        self._update_status()

    def _wake_refresh(self) -> dict:
        """把所有啟用中使用者的喚醒詞與聲紋交給偵測執行緒。回傳 {使用者編號: 錯誤訊息}。"""
        if self.wake.lexicon is None:
            return {}
        entries = [(i, p["wake_words"], self.profiles.voice(i))
                   for i, p in enumerate(self.profiles.items) if p["enabled"]]
        keywords, targets, errors = build_targets(self.wake.lexicon, entries)
        self.slot_words = {t["slot"]: t["keys"] for t in targets}
        if not self.enrolling:              # 錄聲紋時偵測的是那一位的喚醒詞，結束後才換回來
            self.wake.set_targets(keywords, targets, self.sensitivity.value())
        self.wake.voice_threshold = self.settings["voice_threshold"]
        self._wake_hint(errors)
        return errors

    def _wake_hint(self, errors: dict | None = None):
        errors = errors or {}
        lines = []
        if self.slot in errors and self.profiles.items[self.slot]["enabled"]:
            lines.append(f"⚠ {errors[self.slot]}")
        others = [f"{self.profiles.label(i)}：{msg}" for i, msg in errors.items() if i != self.slot]
        if others:
            lines.append("⚠ 以下使用者的喚醒詞無法使用，請修正：" + "；".join(others))
        vp = self.profiles.items[self.slot]["voiceprint"]
        words = split_words(self.profiles.items[self.slot]["wake_words"])
        if self.profiles.voice(self.slot) is not None and vp["phrase"] not in words:
            lines.append(f"聲紋是用「{vp['phrase']}」錄的，換了喚醒詞建議重新錄製。")
        if not self.settings["wake"]:
            lines.append("喚醒詞目前關閉，要到「設定」分頁勾選「啟用喚醒詞」才會生效。")
        lines.append("說出喚醒詞，聽到「叮咚」後說指令，說完停一下就會自動送出。"
                     "喚醒詞三到五個字、不常出現在對話中的效果最好。")
        self.wake_hint.setText("\n".join(lines))

    # ── 使用者分頁 ──────────────────────────────────────────────────
    def _refresh_profile_list(self):
        self.profile_list.blockSignals(True)
        row = self.profile_list.currentRow()
        self.profile_list.clear()
        self.profile_list.addItems([self.profiles.summary(i) for i in range(SLOTS)])
        self.profile_list.setCurrentRow(max(row, 0))
        self.profile_list.blockSignals(False)

    def _profile_select(self, row: int):
        if row < 0:
            return
        self.slot = row
        p = self.profiles.items[row]
        for widget, value in ((self.p_name, p["name"]), (self.p_words, p["wake_words"])):
            widget.blockSignals(True)
            widget.setText(value)
            widget.blockSignals(False)
        self.p_info.blockSignals(True)
        self.p_info.setPlainText(p["info"])
        self.p_info.blockSignals(False)
        self.p_enabled.blockSignals(True)
        self.p_enabled.setChecked(p["enabled"])
        self.p_enabled.blockSignals(False)
        self.profile_title.setText(f"第 {row + 1} 位使用者")
        self.p_voice.setText(f"聲紋：{self.profiles.describe_voice(row)}")
        self.vp_delete.setEnabled(self.profiles.voice(row) is not None)
        if self.wake.lexicon is not None:
            self._wake_refresh()
        else:
            self._wake_hint()
        self._update_status()

    def _profile_changed(self):
        """這位使用者的資料改了：更新清單與偵測。"""
        self._refresh_profile_list()
        self.p_voice.setText(f"聲紋：{self.profiles.describe_voice(self.slot)}")
        self.vp_delete.setEnabled(self.profiles.voice(self.slot) is not None)
        self._wake_refresh()
        self._update_status()

    def _profile_save_text(self):
        p = self.profiles.items[self.slot]
        name, info = self.p_name.text().strip(), self.p_info.toPlainText().strip()
        if (name, info) != (p["name"], p["info"]):
            self.profiles.update(self.slot, name=name, info=info)
            self._refresh_profile_list()

    def _profile_apply_words(self):
        text = "、".join(split_words(self.p_words.text()))
        if self.wake.lexicon is not None:
            _k, _t, errors = build_targets(self.wake.lexicon, [(self.slot, text, None)])
            if errors:
                self.wake_hint.setText(f"⚠ {errors[self.slot]}")
                return
        self.p_words.setText(text)
        self.profiles.update(self.slot, wake_words=text, enabled=True)    # 設了喚醒詞就順便啟用
        self.p_enabled.blockSignals(True)
        self.p_enabled.setChecked(True)
        self.p_enabled.blockSignals(False)
        self._profile_changed()
        self.statusBar().showMessage(f"{self.profiles.label(self.slot)} 的喚醒詞已改成：{text}", 5000)

    def _profile_enabled(self, on: bool):
        if on and not split_words(self.profiles.items[self.slot]["wake_words"]):
            self.p_enabled.blockSignals(True)
            self.p_enabled.setChecked(False)
            self.p_enabled.blockSignals(False)
            self.wake_hint.setText("⚠ 請先輸入喚醒詞並按「套用」。")
            return
        self.profiles.update(self.slot, enabled=on)
        self._profile_changed()

    def _profile_clear(self):
        label = self.profiles.label(self.slot)
        answer = QMessageBox.question(self, "清除使用者", f"確定要清除「{label}」的名稱、資訊、喚醒詞與聲紋嗎？")
        if answer == QMessageBox.StandardButton.Yes:
            self.profiles.clear(self.slot)
            self._profile_select(self.slot)
            self._profile_changed()
            self.statusBar().showMessage(f"已清除「{label}」。", 5000)

    def _mic_wanted(self) -> bool:
        """麥克風要不要開著（JOBS 介面在對話進行中也要開，見 jobs/host.py）。"""
        return self.settings["wake"] or self.enrolling

    def _wake_setup(self):
        """依目前設定開關麥克風聆聽。"""
        self.wake.voice_threshold = self.settings["voice_threshold"]
        on = self.wake_state == "就緒" and self._mic_wanted()
        device = self.mic_box.currentData()
        if on and device is not None:
            if not self.mic.active or self.mic.device_name != device.description():
                if not self.mic.start(device):
                    on = False
                    self.statusBar().showMessage("無法開啟麥克風，請確認裝置或 Windows 的麥克風隱私權設定。", 8000)
        else:
            on = False
        if not on and self.mic.active:
            self.mic.stop()
        mode = (WakeWorker.ENROLL if self.enrolling else WakeWorker.LISTEN if on else WakeWorker.IDLE)
        if not (mode == WakeWorker.LISTEN and self.wake.target == WakeWorker.COMMAND):  # 正在聽指令就不打斷
            self.wake.set_mode(mode)
        if mode != WakeWorker.LISTEN and self.listening:
            self.listening = False
            self.talk.set_recording(False)
        self._update_status()

    def _on_wake_toggled(self, on: bool):
        self.settings["wake"] = on
        self._wake_setup()
        if self.wake.lexicon is not None:
            self._wake_refresh()
        if on:
            words = sorted({w for keys in self.slot_words.values() for w in keys.values()})
            said = "、".join(f"「{w}」" for w in words) or "喚醒詞（請先到「使用者」分頁設定）"
            self.statusBar().showMessage(f"喚醒詞已開啟，說 {said} 就能開始對話。", 6000)

    def _on_sensitivity(self, value: int):
        self.sensitivity_label.setText(SENSITIVITY_NAMES[value])
        self.settings["wake_sensitivity"] = value
        self._wake_refresh()

    def _on_strictness(self, value: int):
        self.strictness_label.setText(f"{value / 100:.2f}")
        self.settings["voice_threshold"] = value / 100
        self.wake.voice_threshold = value / 100

    def _enroll(self):
        slot = self.slot
        words = split_words(self.profiles.items[slot]["wake_words"])
        if self.wake_state != "就緒" or not words or self.wake.lexicon is None:
            return
        keywords, targets, errors = build_targets(self.wake.lexicon, [(slot, self.profiles.items[slot]["wake_words"],
                                                                       None)])
        if errors:
            self.wake_hint.setText(f"⚠ {errors[slot]}")
            return
        self._stop_speaking()
        self.enrolling = True
        self.wake.set_targets(keywords, targets, self.sensitivity.value())   # 只聽這一位的喚醒詞
        self._wake_setup()
        if not self.mic.active:
            self.enrolling = False
            self._wake_refresh()
            self._wake_setup()
            return
        dialog = EnrollDialog(self.wake, words[0], self, who=self.profiles.label(slot))
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        self.enrolling = False
        if accepted:
            self.profiles.set_voice(slot, dialog.samples, words[0])
            self.statusBar().showMessage(f"{self.profiles.label(slot)} 的聲紋已儲存。之後喚醒時狀態列會顯示聲紋相似度。", 8000)
        self._profile_changed()
        self._wake_setup()

    def _delete_voiceprint(self):
        label = self.profiles.label(self.slot)
        answer = QMessageBox.question(self, "刪除聲紋",
                                      f"確定要刪除「{label}」的聲紋嗎？刪除後任何人說他的喚醒詞都會觸發。")
        if answer == QMessageBox.StandardButton.Yes:
            self.profiles.clear_voice(self.slot)
            self._profile_changed()
            self.statusBar().showMessage(f"「{label}」的聲紋已刪除。", 5000)

    # ── 喚醒之後 ────────────────────────────────────────────────────
    def _on_woke(self, slot: int, key: str, score: float):
        if self.recording or self.enrolling:
            self.wake.set_mode(WakeWorker.LISTEN)
            return
        self.speaker = slot
        self.listening = True               # 先設好，下面更新狀態時才不會以為已經閒下來
        self._duck_music()
        self._cancel_chat()                 # 回覆到一半又叫它：打斷，聽新的指令
        self._stop_speaking()
        self._chime()
        self.talk.set_recording(True, "聆聽中")
        word = self.slot_words.get(slot, {}).get(key, "")
        similarity = f"（聲紋相似度 {score:.2f}）" if score >= 0 else ""
        self.statusBar().showMessage(f"聽到{self.profiles.label(slot)}的喚醒詞「{word}」{similarity}，請說指令。", 6000)
        self._update_status()

    def _on_wake_rejected(self, key: str, score: float):
        word = next((w[key] for w in self.slot_words.values() if key in w), "")
        self.statusBar().showMessage(f"聽到喚醒詞「{word}」，但聲紋都不符，已忽略（最接近的相似度 {score:.2f}，"
                                     f"門檻 {self.settings['voice_threshold']:.2f}）。", 6000)

    def _on_wake_command(self, samples):
        self.listening = False
        self.talk.set_recording(False)
        if self.stt_state != "就緒":
            self._update_status()
            return
        self.transcribing = True
        self._update_status()
        speaker = self.speaker
        self._run(self._transcribe, lambda text: self._on_transcribed(text, speaker),
                  self._on_transcribe_failed, to_wav(samples), self.skills.speech_hint())

    def _on_no_command(self):
        self.listening = False
        self.talk.set_recording(False)
        self.statusBar().showMessage("沒有聽到指令，已回到等待喚醒。", 5000)
        self._update_status()

    def _on_speed(self, value: int):
        self.speed_label.setText(f"{value / 100:.2f}×")
        self.settings["speed"] = value / 100
        self.tts.speed = value / 100

    # ── 裝置與攝影機 ────────────────────────────────────────────────
    def _fill(self, box: QComboBox, devices, saved: str, default):
        """重填下拉選單：優先保留目前選的，其次上次存的，最後用系統預設裝置。"""
        wanted = [box.currentText(), saved, default.description()]
        box.blockSignals(True)
        box.clear()
        for d in devices:
            box.addItem(d.description(), d)
        index = next((i for name in wanted if name and (i := box.findText(name)) >= 0), 0)
        box.setCurrentIndex(index)
        box.setEnabled(box.count() > 1)
        box.blockSignals(False)

    def _refresh_devices(self):
        cams, mics, spks = QMediaDevices.videoInputs(), QMediaDevices.audioInputs(), QMediaDevices.audioOutputs()
        self._fill(self.cam_box, cams, self.settings["camera"], QMediaDevices.defaultVideoInput())
        self._fill(self.mic_box, mics, self.settings["microphone"], QMediaDevices.defaultAudioInput())
        self._fill(self.spk_box, spks, self.settings["speaker"], QMediaDevices.defaultAudioOutput())
        self.cam_btn.setEnabled(bool(cams))

        def describe(name, n):
            return f"{name}：沒有找到" if n == 0 else f"{name}：只有一台，已自動選擇" if n == 1 else f"{name}：找到 {n} 台，請選擇"
        self.device_hint.setText("；".join([describe("攝影機", len(cams)), describe("麥克風", len(mics)),
                                           describe("喇叭", len(spks))]))
        self.player.set_device(self.spk_box.currentData())
        if self.camera.active and self.cam_box.count() == 0:
            self._toggle_camera()
        self._wake_setup()                  # 麥克風換了的話，喚醒詞跟著換

    def _remember(self, key: str, box: QComboBox):
        self.settings[key] = box.currentText()

    def _on_mic_picked(self):
        self._remember("microphone", self.mic_box)
        self._wake_setup()

    def _on_speaker_picked(self):
        self._remember("speaker", self.spk_box)
        self.player.set_device(self.spk_box.currentData())

    def _on_camera_picked(self):
        self._remember("camera", self.cam_box)
        if self.camera.active:
            self.camera.start(self.cam_box.currentData())

    def _toggle_camera(self):
        if self.camera.active:
            self.camera.stop()
            self.preview.setPixmap(QPixmap())
            self.preview.setText("攝影機未開啟")
        elif self.cam_box.currentData() is not None:
            self.preview.setText("正在開啟攝影機……")
            self.camera.start(self.cam_box.currentData())
        self._set_camera_badge(self.camera.active)
        self._update_status()

    def _set_camera_badge(self, on: bool):
        self.cam_badge.setText("●  攝影機使用中" if on else "攝影機已關閉")
        self.cam_badge.setObjectName("camOn" if on else "camOff")
        self.cam_badge.style().unpolish(self.cam_badge)
        self.cam_badge.style().polish(self.cam_badge)
        self.cam_btn.setText("關閉" if on else "開啟")

    def _on_frame(self, image):
        now = time.monotonic()
        if now - self.last_frame < 1 / 20:      # 預覽最多每秒 20 張
            return
        self.last_frame = now
        self.preview.setPixmap(QPixmap.fromImage(image).scaled(
            *PREVIEW, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation))

    # ── 記憶與設定 ──────────────────────────────────────────────────
    def _refresh_memory(self):
        self.memory_list.clear()
        self.memory_list.addItems([m["text"] for m in self.memory.items])
        self._update_status()

    def _add_memory(self):
        self.memory.add(self.memory_input.text())
        self.memory_input.clear()
        self._refresh_memory()

    def _remove_memory(self):
        if self.memory_list.currentRow() >= 0:
            self.memory.remove(self.memory_list.currentRow())
            self._refresh_memory()

    def _apply_prompt(self):
        self.settings["system_prompt"] = self.prompt_edit.toPlainText().strip()
        self.statusBar().showMessage("提示詞已套用，下一則訊息開始生效。", 5000)

    def _reset_prompt(self):
        self.prompt_edit.setPlainText(Settings.DEFAULTS["system_prompt"])
        self._apply_prompt()

    # ── 結束 ────────────────────────────────────────────────────────
    def closeEvent(self, event):
        self._cancel_chat()
        self.skills.each("stop")            # 關掉程式時音樂也停
        self.mic.stop()
        self.wake.shutdown()
        self.wake.wait(3000)
        self.player.stop()
        self.camera.stop()
        self.tts.shutdown()
        self.tts.wait(3000)
        self.engine.stop()
        self.whisper.stop()
        for task in list(self.tasks):       # 還在載入時就關閉：伺服器已停，等載入的執行緒收尾
            task.wait(5000)
        super().closeEvent(event)
