"""對話區：使用者訊息淺藍靠右，AI 回覆淺灰靠左並帶名稱。"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget


class Bubble(QFrame):
    def __init__(self, text: str, name: str | None = None, mine: bool = False):
        """mine：使用者說的（靠右、淺藍）。name：顯示在上方的名字（AI 一定有；使用者用喚醒詞觸發時才有）。"""
        super().__init__()
        self.setObjectName("userBubble" if mine else "aiBubble")
        align = (Qt.AlignmentFlag.AlignRight if mine else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 8)
        lay.setSpacing(1)
        if name:
            title = QLabel(name)
            title.setObjectName("bubbleName")
            title.setAlignment(align)
            lay.addWidget(title)
        self.body = QLabel(text)
        self.body.setTextFormat(Qt.TextFormat.PlainText)
        self.body.setWordWrap(True)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body.setAlignment(align)
        lay.addWidget(self.body)

    def set_text(self, text: str):
        self.body.setText(text)


class ChatView(QScrollArea):
    def __init__(self, ai_name: str):
        super().__init__()
        self.ai_name = ai_name
        self.setObjectName("chat")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("chatBody")
        self.rows = QVBoxLayout(body)
        self.rows.setContentsMargins(8, 8, 8, 8)
        self.rows.setSpacing(8)
        self.rows.addStretch(1)
        self.setWidget(body)
        self.verticalScrollBar().rangeChanged.connect(lambda _lo, hi: self.verticalScrollBar().setValue(hi))

    def _add(self, bubble: Bubble, left: bool) -> Bubble:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if left:
            row.addWidget(bubble, 78)
            row.addStretch(22)
        else:
            row.addStretch(22)
            row.addWidget(bubble, 78)
        self.rows.insertLayout(self.rows.count() - 1, row)
        return bubble

    def add_user(self, text: str, name: str | None = None) -> Bubble:
        return self._add(Bubble(text, name, mine=True), left=False)

    def add_ai(self, text: str = "") -> Bubble:
        return self._add(Bubble(text, self.ai_name), left=True)

    def clear(self):
        while self.rows.count() > 1:
            row = self.rows.takeAt(0).layout()
            while row.count():
                item = row.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            row.deleteLater()
