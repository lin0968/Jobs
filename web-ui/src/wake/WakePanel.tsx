import { useContext, useEffect, useRef, useState } from "react";
import { Icon } from "../ui/icons";
import { cleanWord, RECORD_SECONDS } from "./audio";
import { WakeContext } from "./useWake";

const stateText = {
  off: "已關閉", loading: "準備模型與麥克風…", listening: "正在等候喚醒詞",
  recording: "錄製中", analyzing: "正在建立聲紋…", checking: "確認喚醒中…",
  paused: "已暫停", failed: "無法啟動",
};
interface Edit { slot: number; name: string; mode: "record" | "manage" | "delete" }

export function WakePanel() {
  const wake = useContext(WakeContext)!;
  const { prefs, error, notice, enabled, stage, busy, record, meter, cancel, refresh } = wake;
  const editor = useRef<HTMLDivElement>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const [edit, setEdit] = useState<Edit | null>(null);

  useEffect(() => {
    void refresh();
    return cancel;
  }, [refresh, cancel]);
  useEffect(() => {
    setEdit(null);
    setDraft(null);
  }, [prefs?.revision]);

  useEffect(() => {
    editor.current?.scrollIntoView({ block: "nearest" });
  }, [edit?.slot, edit?.mode, !!record]);

  if (!prefs) return (
    <div className="pref-feedback" role="status">
      {error || "讀取中…"}{error && <button type="button" onClick={wake.restart}>重試</button>}
    </div>
  );

  const locked = !!record || busy;
  const word = draft ?? prefs.keyword;
  const current = prefs.prints.find((p) => p.slot === edit?.slot);
  const name = edit?.name.trim() ?? "";
  const saveWord = () => void wake.save(prefs.revision,
    { type: "set_keyword", keyword: cleanWord(word) }, "喚醒詞已更新");
  return (
    <div className="wake">
      {!edit && <div className="wake-switch">
        <div><strong>在這台裝置上啟用</strong><small role="status">{stateText[stage]}</small></div>
        <button type="button" role="switch" aria-label="在這台裝置上啟用語音喚醒" aria-checked={enabled}
          disabled={locked} onClick={() => wake.toggle(!enabled)}><span /></button>
      </div>}
      {!edit && <p>網頁在前景時，說「{prefs.keyword}」，等紅色麥克風亮起再提問。待機收音只在裝置上處理。</p>}
      {error && <div className="pref-feedback pref-error" role="alert">{error}
        {!locked && <button type="button" onClick={wake.restart}>重試</button>}
      </div>}
      {!error && !record && notice && <div className="pref-feedback" role="status">{notice}</div>}
      {!edit && <form onSubmit={(e) => { e.preventDefault(); if (!locked && cleanWord(word) !== prefs.keyword) saveWord(); }}>
        <label className="wake-title" htmlFor="wake-word">喚醒詞</label>
        <div className="wake-input">
          <input id="wake-word" value={word} autoComplete="off" maxLength={32} disabled={locked}
            onChange={(e) => setDraft(e.target.value)} />
          <button type="submit" className="pref-primary" disabled={locked || cleanWord(word) === prefs.keyword}>儲存</button>
        </div>
        <small>2 至 10 個中文字，或最多 4 個英文單字。預設為「賈維斯」。</small>
      </form>}
      <div className="wake-title">聲紋 <small>{prefs.prints.length} / 3</small></div>
      <p>{prefs.prints.length ? "符合任一筆聲紋才能用語音喚醒。" : "尚無聲紋，任何人說出喚醒詞都能喚醒。"}</p>
      {edit ? (
        <div className="voice-edit" ref={editor}>
          {edit.mode === "delete" ? (
            <>
              <strong>刪除「{current?.name}」的聲紋？</strong>
              {prefs.prints.length === 1 && <p>刪除最後一筆後，任何人都能用喚醒詞喚醒。</p>}
              <div className="pref-actions">
                <button type="button" disabled={busy} onClick={() => setEdit(null)}>取消</button>
                <button type="button" className="pref-danger" disabled={busy}
                  onClick={() => void wake.save(prefs.revision, { type: "remove", slot: edit.slot }, "已刪除聲紋")}>確認刪除</button>
              </div>
            </>
          ) : (
            <>
              <label>聲紋 {edit.slot} 的名稱
                <input aria-label="聲紋名稱" autoComplete="off" value={edit.name} disabled={locked}
                  onChange={(e) => setEdit({ ...edit, name: Array.from(e.target.value).slice(0, 20).join("") })} />
              </label>
              {edit.mode === "manage" ? (
                <div className="pref-actions">
                  <button type="button" disabled={busy} onClick={() => setEdit(null)}>取消</button>
                  <button type="button" disabled={busy} onClick={() => setEdit({ ...edit, mode: "record" })}>重新錄製</button>
                  <button type="button" className="pref-primary" disabled={busy || !name || name === current?.name}
                    onClick={() => void wake.save(prefs.revision, { type: "rename", slot: edit.slot, name }, "已修改聲紋名稱")}>儲存名稱</button>
                </div>
              ) : (
                <>
                  <p>看到「請開始說話」後，用平常的音量說三次「{prefs.keyword}」。錄製 {RECORD_SECONDS} 秒後自動儲存{current ? "並取代原聲紋" : ""}。</p>
                  {record && (
                    <div className="wake-meter" role="status">
                      <strong>{stage === "recording" ? "請開始說話，剩餘 " + Math.ceil((1 - meter.progress) * RECORD_SECONDS) + " 秒" :
                        stage === "analyzing" ? "正在建立聲紋…" : "正在準備，請稍候…"}</strong>
                      <progress max="1" value={meter.progress} aria-label="錄製進度" />
                      <meter min="0" max="1" value={meter.level} aria-label="麥克風音量" />
                    </div>
                  )}
                  {!wake.available && <small>請在連線正常、對話結束後錄製。</small>}
                  <div className="pref-actions">
                    <button type="button" disabled={busy} onClick={() => { cancel(); setEdit(null); }}>取消</button>
                    {!record && <button type="button" className="pref-primary"
                      disabled={busy || !wake.available || !name} onClick={() => wake.start(edit.slot, name)}>
                      <Icon name="mic" />開始錄製
                    </button>}
                  </div>
                </>
              )}
            </>
          )}
        </div>
      ) : (
        <ul className="voice-list">
          {[1, 2, 3].map((slot) => {
            const saved = prefs.prints.find((p) => p.slot === slot);
            const title = saved?.name ?? "聲紋 " + slot;
            return (
              <li key={slot}>
                <span className="voice-number" data-saved={!!saved}>{slot}</span>
                <strong>{saved ? title : "尚未錄製"}</strong>
                <button type="button" disabled={locked} aria-label={(saved ? "編輯" : "錄製") + "聲紋 " + slot}
                  onClick={() => setEdit({ slot, name: title, mode: saved ? "manage" : "record" })}>
                  <Icon name={saved ? "pencil" : "mic"} />{saved ? "編輯" : "錄製"}
                </button>
                {saved && <button type="button" className="pref-icon pref-danger" aria-label={"刪除聲紋 " + slot}
                  disabled={locked} onClick={() => setEdit({ slot, name: title, mode: "delete" })}><Icon name="trash" /></button>}
              </li>
            );
          })}
        </ul>
      )}
      <small>僅保存聲紋特徵，聲紋錄音不會上傳。請取得錄音者同意。聲紋可能誤判或被錄音重播，只用於語音喚醒，不用於登入。</small>
    </div>
  );
}
