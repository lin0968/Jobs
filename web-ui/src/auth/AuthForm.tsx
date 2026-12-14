import { useEffect, useState, type FormEvent } from "react";
import type { CountryCode } from "libphonenumber-js";
import type { AuthRequest, Gender } from "../protocol";
import { Icon } from "../ui/icons";
import { countries, loginId, looksLikePhone, phoneNumber } from "./phone";
import { submitAccount } from "./session";

function PasswordField({ label, confirm = false, login = false }: {
  label: string;
  confirm?: boolean;
  login?: boolean;
}) {
  const [visible, setVisible] = useState(false);
  const id = confirm ? "confirm_password" : "password";
  const action = (visible ? "隱藏" : "顯示") + label;
  return (
    <div className="account-field">
      <div className="account-label">
        <label htmlFor={id}>{label}</label>
        {login && <a className="account-link" href="#forgot">忘記密碼？</a>}
      </div>
      <div className="account-input">
        <Icon name="lock" />
        <input
          id={id} name={id} type={visible ? "text" : "password"}
          autoComplete={login ? "current-password" : "new-password"}
          placeholder={login ? "請輸入密碼" : confirm ? "再次輸入密碼" : "至少 8 個字元"}
          required minLength={login ? 1 : 8} maxLength={256}
        />
        <button type="button" className="account-eye" aria-label={action}
          aria-pressed={visible} title={action} onClick={() => setVisible(!visible)}>
          <Icon name={visible ? "eye_off" : "eye"} />
        </button>
      </div>
    </div>
  );
}

function Region({ value, change }: {value: CountryCode; change: (country: CountryCode) => void}) {
  return (
    <select aria-label="國家或地區及國碼" className="account-region" autoComplete="tel-country-code"
      value={value} onChange={(e) => change(e.target.value as CountryCode)}>
      {countries.map(({code, label}) => <option key={code} value={code}>{label}</option>)}
    </select>
  );
}

function currentPage() {
  return location.hash === "#register" ? "register" : location.hash === "#forgot" ? "forgot" : "login";
}

export function AuthForm({ onLogin }: { onLogin: (name: string) => void }) {
  const [page, setPage] = useState(currentPage);
  const [identifier, setIdentifier] = useState("");
  const [country, setCountry] = useState<CountryCode>("TW");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState(false);
  const login = page === "login";
  const register = page === "register";

  useEffect(() => {
    const change = () => {
      setProblem("");
      setNotice("");
      setPage(currentPage());
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);

  useEffect(() => {
    document.querySelector(".account")?.scrollTo(0, 0);
  }, [page]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    setNotice("");
    setProblem("");
    const form = new FormData(event.currentTarget);
    const read = (key: string) => String(form.get(key) ?? "");
    const password = read("password");
    const username = read("username").trim();
    let data: AuthRequest;
    if (login) {
      const id = loginId(read("identifier"), country);
      if (!id) return setProblem("請確認登入資料。若使用手機，請選擇正確的國碼。");
      data = { type: "login", identifier: id, password };
    } else {
      const confirm_password = read("confirm_password");
      if (password !== confirm_password) return setProblem("兩次輸入的密碼不一致，請再確認。");
      const account = { username, email: read("email").trim(), password, confirm_password };
      if (register) {
        const phone = phoneNumber(read("phone"), country);
        if (!phone) return setProblem("手機號碼格式不正確，請確認號碼與國碼。");
        data = { type: "register", ...account, phone, gender: read("gender") as Gender, age: Number(read("age")) };
      } else {
        data = { type: "reset_password", ...account };
      }
    }
    setPending(true);
    try {
      const reply = await submitAccount(data);
      if (reply.type === "error") return setProblem(reply.message);
      history.replaceState(null, "", location.pathname + location.search);
      if (reply.type === "signed_in") return onLogin(reply.username);
      if (reply.type === "registered" || reply.type === "password_reset") {
        setNotice(reply.type === "registered" ? "註冊成功，請登入。" : "密碼已更新，請用新密碼登入。");
        setIdentifier(username);
        setPage("login");
      }
    } catch {
      setProblem("暫時無法連線，請確認網路後再試。");
    } finally {
      setPending(false);
    }
  }

  return (
    <section className={"glass account-panel account-" + page} aria-labelledby="account-title">
      <header>
        <h1 id="account-title">{login ? "歡迎回來" : register ? "建立帳號" : "重設密碼"}</h1>
        <p>{login ? "登入你的 Ssun 帳號" : register ? "使用電子信箱註冊 Ssun" : "請輸入帳號、註冊時的信箱與新密碼。"}</p>
      </header>
      {notice && <p className="account-notice" role="status"><Icon name="check" />{notice}</p>}
      <form key={page} onSubmit={submit} autoComplete="on" aria-busy={pending}>
        {login ? (
          <div className="account-field">
            <label htmlFor="identifier">帳號、信箱或手機</label>
            <div className="account-input">
              {looksLikePhone(identifier) && !identifier.trim().startsWith("+")
                ? <Region value={country} change={setCountry} /> : <Icon name="account" />}
              <input id="identifier" name="identifier" autoComplete="username" autoCapitalize="none" spellCheck={false}
                value={identifier} onChange={(e) => setIdentifier(e.target.value)}
                placeholder="輸入帳號、信箱或手機號碼" required maxLength={254} />
            </div>
          </div>
        ) : (
          <>
            <div className="account-field">
              <label htmlFor="username">帳號</label>
              <div className="account-input">
                <Icon name="account" />
                <input name="username" id="username" autoComplete="username" autoCapitalize="none" spellCheck={false}
                  required minLength={2} maxLength={32} placeholder={register ? "文字開頭，2 至 32 字" : "請輸入帳號"} />
              </div>
            </div>
            <div className="account-field">
              <label htmlFor="email">電子信箱</label>
              <div className="account-input">
                <Icon name="mail" />
                <input name="email" id="email" type="email" autoComplete="email" required maxLength={254}
                  placeholder="name@example.com" />
              </div>
            </div>
          </>
        )}
        <PasswordField label={login || register ? "密碼" : "新密碼"} login={login} />
        {!login && <PasswordField label={register ? "確認密碼" : "確認新密碼"} confirm />}
        {register && (
          <>
            <div className="account-field account-wide">
              <label htmlFor="phone">手機號碼</label>
              <div className="account-input">
                <Region value={country} change={setCountry} />
                <input type="tel" id="phone" name="phone" autoComplete="tel-national"
                  placeholder={country === "TW" ? "0912 345 678" : "請輸入手機號碼"} maxLength={32} required />
              </div>
            </div>
            <div className="account-pair account-wide">
              <div className="account-field">
                <label htmlFor="gender">性別</label>
                <select className="account-input" name="gender" id="gender" required defaultValue="">
                  <option value="" disabled>請選擇</option>
                  <option value="female">女性</option><option value="male">男性</option>
                  <option value="other">其他</option><option value="undisclosed">不透露</option>
                </select>
              </div>
              <div className="account-field">
                <label htmlFor="age">年齡</label>
                <div className="account-input">
                  <input type="number" id="age" name="age" inputMode="numeric" min={1} max={120} required placeholder="實歲" />
                  <span>歲</span>
                </div>
              </div>
            </div>
            <p className="account-note account-wide">性別與年齡僅用於使用者分析。</p>
          </>
        )}
        {problem && <p className="account-error account-wide" role="alert">{problem}</p>}
        <button className="account-primary account-wide" type="submit" disabled={pending}>
          {pending ? "處理中…" : login ? "登入" : register ? "註冊" : "重設密碼"} <Icon name="arrow_right" />
        </button>
      </form>
      <footer>
        {login ? <>還沒有帳號？<a className="account-link" href="#register">立即註冊</a></> :
          <>{register && "已經有帳號？"}<a className="account-link" href="#login">返回登入</a></>}
      </footer>
    </section>
  );
}
