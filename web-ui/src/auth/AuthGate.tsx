import { createContext, useEffect, useState, type ReactNode } from "react";
import { CONFIG } from "../config";
import { Orb } from "../ui/Orb";
import { AuthForm } from "./AuthForm";
import { getUsername, hasSession, logout, SESSION_ENDED } from "./session";
import "../styles/account.css";

export const AccountContext = createContext("");

export function AuthGate({ children }: { children: ReactNode }) {
  const [name, setName] = useState("");
  const [checking, setChecking] = useState(hasSession);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    let active = true;
    const signedOut = () => {
      setName("");
      setChecking(false);
      setUnavailable(false);
    };
    const check = async () => {
      if (!hasSession()) return signedOut();
      try {
        const user = await getUsername();
        if (active && hasSession()) setName(user);
      } catch {
        if (active && hasSession()) setUnavailable(true);
      } finally {
        if (active) setChecking(false);
      }
    };
    const restore = (e: PageTransitionEvent) => {
      if (e.persisted) void check();
    };
    window.addEventListener(SESSION_ENDED, signedOut);
    window.addEventListener("pageshow", restore);
    void check();
    return () => {
      active = false;
      window.removeEventListener(SESSION_ENDED, signedOut);
      window.removeEventListener("pageshow", restore);
    };
  }, []);

  if (name) {
    return (
      <AccountContext.Provider value={name}>
        {children}
        {CONFIG.role === "face" && <button className="face-logout" onClick={logout}>登出</button>}
      </AccountContext.Provider>
    );
  }

  return (
    <main className="account">
      <div className="stage__bg" aria-hidden="true" />
      <div className="account-layout">
        <div className="account-brand">
          <Orb variant="idle" size="md" />
          <div className="account-wordmark">Ssun <span>JOBS</span></div>
        </div>
        {checking || unavailable ? (
          <section className="glass account-panel" role="status">
            {checking ? "正在確認登入狀態…" : (
              <>
                <h1>暫時無法連線</h1>
                <button className="account-primary" onClick={() => location.reload()}>重新連線</button>
                <button className="account-link" onClick={logout}>返回登入</button>
              </>
            )}
          </section>
        ) : <AuthForm onLogin={setName} />}
      </div>
    </main>
  );
}
