// 文字輸入（觸控備援）：送 user_text，等同說了這句話。
import { useState, type FormEvent } from "react";

export function TextInputSheet({
  initial = "",
  listening = false,
  canSend,
  onSend,
  onClose,
}: {
  initial?: string;
  /** 麥克風正在等追問：只看畫面的人要知道現在說話也會被收到 */
  listening?: boolean;
  canSend: boolean;
  onSend: (text: string) => boolean;
  onClose: () => void;
}) {
  const [text, setText] = useState(initial);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (t && onSend(t)) setText("");
  };
  return (
    <form
      className={listening ? "glass kb-sheet kb-sheet--listening" : "glass kb-sheet"}
      onSubmit={submit}
      // 按 ✕ 或點輸入列時不可以傳到底下（會把回答一起收掉）
      onPointerDown={(e) => e.stopPropagation()}
      onClick={(e) => e.stopPropagation()}
    >
      <input
        autoFocus
        value={text}
        enterKeyHint="send"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => e.key === "Escape" && onClose()}
        placeholder={!canSend ? "未連線，無法送出" : listening ? "🎤 麥克風在聽：可以直接說，或在這裡打字…" : "輸入要說的話…"}
        aria-label="文字輸入"
      />
      <button type="submit" disabled={!canSend || !text.trim()}>
        送出
      </button>
      <button type="button" className="kb-sheet__close" onClick={onClose} aria-label="關閉">
        ✕
      </button>
    </form>
  );
}
