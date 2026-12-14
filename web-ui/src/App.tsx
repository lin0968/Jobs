// 進入點：依 ?role 與 ?demo 選擇連線方式與畫面。
import { AuthGate } from "./auth/AuthGate";
import { CONFIG } from "./config";
import { useAgent } from "./connection/useAgent";
import { DemoPanel } from "./demo/DemoPanel";
import { useDemoAgent } from "./demo/useDemoAgent";
import { FaceApp } from "./face/FaceApp";
import { useWakeLock } from "./hooks/useWakeLock";
import { BodyApp } from "./BodyApp";

export default function App() {
  useWakeLock();
  return CONFIG.demo ? <DemoApp /> : <AuthGate><LiveApp /></AuthGate>;
}

function LiveApp() {
  const api = useAgent(CONFIG.role);
  return CONFIG.role === "face" ? <FaceApp api={api} /> : <BodyApp api={api} />;
}

/** demo 時鐘固定 2026-11-26（星期四）09:41，與選稿一致；?clock=live 使用真實時間 */
const DEMO_TIME = new Date(2026, 10, 26, 9, 41);

function DemoApp() {
  const { api, demo } = useDemoAgent(CONFIG.demoScreen);
  if (CONFIG.role === "face") return <FaceApp api={api} />;
  return (
    <BodyApp
      api={api}
      fixedTime={CONFIG.liveClock ? undefined : DEMO_TIME}
      demoBattery={{ level: 0.85, charging: true }}
      overlay={(uiLabel) => <DemoPanel demo={demo} uiLabel={uiLabel} />}
    />
  );
}
