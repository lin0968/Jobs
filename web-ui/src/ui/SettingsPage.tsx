import { useContext, useEffect, useRef, useState } from "react";
import { AccountContext } from "../auth/AuthGate";
import { logout, memberFetch } from "../auth/session";
import type { Gender, MemberSettings, ServiceProvider, SettingsChange } from "../protocol";
import { WakePanel } from "../wake/WakePanel";
import { Icon } from "./icons";

const tabs = [
  { id: "profile", icon: "account", name: "個人資訊", short: "個人" },
  { id: "wake", icon: "mic", name: "語音喚醒", short: "喚醒" },
  { id: "prompt", icon: "prompt", name: "系統提示詞", short: "提示詞" },
  { id: "services", icon: "link", name: "關聯帳號管理", short: "帳號" },
  { id: "about", icon: "info", name: "程式資訊", short: "關於" },
] as const;
type Tab = (typeof tabs)[number]["id"];
const genders: Record<Gender, string> = { female: "女", male: "男", other: "其他", undisclosed: "不透露" };

const platforms: { id: ServiceProvider; name: string; href: string; mark: string }[] = [
  { id: "apple_music", name: "Apple Music", href: "https://music.apple.com/tw/", mark: "♫" },
  { id: "google", name: "Google", href: "https://accounts.google.com/", mark: "G" },
  { id: "netflix", name: "Netflix", href: "https://www.netflix.com/login", mark: "N" },
];

function Profile({ data }: { data: MemberSettings }) {
  const [reveal, setReveal] = useState(false);
  const label = reveal ? "隱藏聯絡資料" : "顯示聯絡資料";
  return (
    <>
      <div className="profile-head">
        <span className="profile-avatar" aria-hidden="true">{Array.from(data.username)[0].toUpperCase()}</span>
        <div><small>Ssun 會員</small><strong>{data.username}</strong></div>
        <button type="button" className="pref-icon" title={label} aria-label={label} onClick={() => setReveal(!reveal)}>
          <Icon name={reveal ? "eye_off" : "eye"} />
        </button>
      </div>
      <dl className="profile-rows">
        <div><dt>電子信箱</dt><dd>{reveal ? data.email : "••••••@••••"}</dd></div>
        <div><dt>手機號碼</dt><dd>{reveal ? data.phone : "•••• ••• " + data.phone.slice(-3)}</dd></div>
        <div><dt>性別</dt><dd>{genders[data.gender]}</dd></div>
        <div><dt>年齡</dt><dd>{data.age} 歲</dd></div>
      </dl>
    </>
  );
}

type Save = (change: SettingsChange, message: string) => Promise<boolean>;

function Services({ data, busy, save }: { data: MemberSettings | null; busy: boolean; save: Save }) {
  const [editor, setEditor] = useState<{ id: ServiceProvider; note: string; remove: boolean } | null>(null);
  return (
    <>
      <p>備註只供自己辨識，請勿填入密碼。官方登入會另開網頁，尚未授權 Ssun 使用會員權益。</p>
      <ul className="service-list">
        {platforms.map(({ id, name, href, mark }) => {
          const account = data?.services.find((s) => s.provider === id);
          const editing = editor?.id === id;
          return (
            <li key={id}>
              <div className="service-row">
                <span className={"service-mark service-mark--" + id} aria-hidden="true">{mark}</span>
                <div className="service-name">
                  <strong>{name}</strong>
                  <a href={href} target="_blank" rel="noopener noreferrer" aria-label={name + " 官方登入（另開視窗）"}>
                    官方登入 <Icon name="external" />
                  </a>
                </div>
                <div className="service-actions">
                  {!editing && data && (
                    <>
                      <button type="button" disabled={busy} aria-label={(account ? "編輯 " : "新增 ") + name}
                        onClick={() => setEditor({ id, note: account?.note ?? "", remove: false })}>
                        <Icon name={account ? "pencil" : "plus"} />{account ? "編輯" : "新增"}
                      </button>
                      {account && (
                        <button type="button" className="pref-icon pref-danger" disabled={busy} aria-label={"移除 " + name}
                          onClick={() => setEditor({ id, note: "", remove: true })}><Icon name="trash" /></button>
                      )}
                    </>
                  )}
                </div>
              </div>
              {account && !editing && <div className="service-note">{account.note || "已新增，尚無備註"}</div>}
              {editing && (
                <form className="service-editor" onSubmit={async (e) => {
                  e.preventDefault();
                  if (busy) return;
                  const ok = editor.remove
                    ? await save({ type: "remove_service", provider: id }, "已移除 " + name)
                    : await save({ type: "save_service", provider: id, note: editor.note }, "已儲存 " + name);
                  if (ok) setEditor(null);
                }}>
                  {editor.remove ? (
                    <p>移除 {name} 和備註？這不會取消平台訂閱。</p>
                  ) : (
                    <label>帳號備註
                      <input autoFocus autoComplete="off" placeholder="例如：家庭方案（選填）" disabled={busy}
                        value={editor.note} onChange={(e) => setEditor({ ...editor, note: Array.from(e.target.value).slice(0, 80).join("") })} />
                    </label>
                  )}
                  <div className="pref-actions">
                    <button type="button" disabled={busy} onClick={() => setEditor(null)}>取消</button>
                    <button type="submit" disabled={busy} className={editor.remove ? "pref-danger" : "pref-primary"}>
                      {editor.remove ? "確認移除" : "儲存備註"}
                    </button>
                  </div>
                </form>
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}

function About({ data }: { data: MemberSettings | null }) {
  return (
    <div className="pref-about">
      <div className="profile-head">
        <span className="profile-avatar" aria-hidden="true">S</span>
        <div>
          <strong>Ssun JOBS</strong>
          <small>{data ? "Agent v" + data.agent_version + "　·　通訊協定 v" + data.protocol : "智慧助理"}</small>
        </div>
      </div>
      <h3>免責聲明</h3>
      <p>AI 回答可能有誤或遺漏。涉及健康、金錢或安全時，請查證內容並諮詢專業人員。執行重要操作前，請先確認對象與內容。</p>
      <h3>資料與隱私</h3>
      <p>對話文字與語音會送到伺服器處理，可能留存紀錄。喚醒前的收音留在裝置，只有錄製聲紋或偵測到喚醒詞需要比對時才會傳送聲紋特徵。提示詞和帳號備註會儲存在你的會員帳號下，請勿輸入密碼、驗證碼或其他機密資料。</p>
      <p>第三方服務的登入與訂閱由各平台管理。使用共用裝置時，離開前請分別登出。</p>
      <h3>語音模型與授權</h3>
      <p><a href="/wake/v1/NOTICE.txt" target="_blank" rel="noopener noreferrer">模型與詞典來源</a> · <a href="/wake/v1/LICENSE-APACHE.txt" target="_blank" rel="noopener noreferrer">Apache 2.0</a> · <a href="/wake/v1/LICENSE-CMUDICT.txt" target="_blank" rel="noopener noreferrer">CMUdict</a></p>
    </div>
  );
}

export function SettingsPage() {
  const username = useContext(AccountContext);
  const [tab, setTab] = useState<Tab>("profile");
  const [data, setData] = useState<MemberSettings | null>(null);
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!username) return;
    const controller = new AbortController();
    const signal = controller.signal;
    setError("");
    void memberFetch("/api/settings", { signal }).then(async (res) => {
      if (!res.ok) throw new Error();
      const value: MemberSettings = await res.json();
      if (signal.aborted) return;
      setData(value);
      setPrompt(value.system_prompt);
    }).catch(() => {
      if (!signal.aborted) setError("暫時無法讀取設定");
    });
    return () => controller.abort();
  }, [username, retry]);

  const save: Save = async (change, message) => {
    if (!data || busy) return false;
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const res = await memberFetch("/api/settings", {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(change),
      });
      if (!res.ok) {
        const reply = await res.json();
        setError(reply.message || "無法儲存，請稍後再試");
        return false;
      }
      const value: MemberSettings = await res.json();
      setData(value);
      if (change.type === "set_prompt") setPrompt(value.system_prompt);
      setNotice(message);
      return true;
    } catch {
      setError("連線中斷，請確認網路後重試");
      return false;
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="prefs glass" aria-label="設定">
      <nav className="prefs-nav" aria-label="設定分頁">
        <h1>設定</h1>
        {tabs.map(({ id, name, icon, short }) => (
          <button key={id} type="button" aria-current={tab === id ? "page" : undefined}
            aria-label={name} disabled={busy} onClick={() => {
              if (id === tab) return;
              setTab(id);
              setNotice("");
              if (data) setError("");
              panel.current?.scrollTo(0, 0);
            }}>
            <Icon name={icon} />
            <span>{name}</span><span className="prefs-short">{short}</span>
          </button>
        ))}
      </nav>
      <div className="prefs-panel" ref={panel}>
        <h2>{tabs.find((t) => t.id === tab)?.name}</h2>
        {!username && <p>展示模式未登入，無法讀取或修改會員資料。</p>}
        {tab !== "wake" && username && !data && !error && <p role="status">讀取中…</p>}
        {tab === "profile" && (
          <>
            {data && <Profile data={data} />}
            {username && <button type="button" className="pref-danger" onClick={logout}><Icon name="logout" />登出</button>}
          </>
        )}
        {tab === "wake" && username && <WakePanel />}
        {tab === "prompt" && data && (
          <>
            <p>補充你希望 Ssun 怎麼回答。儲存後從下一次提問生效，留空使用預設設定。</p>
            <textarea aria-label="系統提示詞" rows={6} value={prompt} disabled={busy}
              placeholder="例如：用繁體中文回答，先講重點，再列出步驟。"
              onChange={(e) => {
                setPrompt(Array.from(e.target.value).slice(0, 1200).join(""));
                setNotice("");
              }} />
            <div className="prompt-count">{Array.from(prompt).length} / 1200</div>
            <div className="pref-actions">
              <button type="button" disabled={busy || (!prompt && !data.system_prompt)}
                onClick={() => void save({ type: "set_prompt", system_prompt: "" }, "已恢復預設，從下一次提問生效")}>
                <Icon name="refresh" />恢復預設
              </button>
              <button type="button" className="pref-primary" disabled={busy || prompt === data.system_prompt}
                onClick={() => void save({ type: "set_prompt", system_prompt: prompt }, "已儲存，從下一次提問生效")}>
                <Icon name="check" />儲存
              </button>
            </div>
          </>
        )}
        {tab === "services" && <Services data={data} busy={busy} save={save} />}
        {tab === "about" && <About data={data} />}
        {tab !== "wake" && error && <div className="pref-feedback pref-error" role="alert">{error}
          {!data && <button type="button" onClick={() => setRetry((n) => n + 1)}>重試</button>}
        </div>}
        <div className="pref-feedback" role="status">{busy ? "儲存中…" : notice}</div>
      </div>
    </section>
  );
}
