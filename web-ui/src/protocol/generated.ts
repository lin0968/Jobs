/* eslint-disable */
// 此檔由 `npm run gen:protocol` 自動產生，請勿手動修改。
// 來源：protocol/schema/（11 個檔案）

export type AuthReply =
  | {
      token: string;
      type: "signed_in";
      username: string;
    }
  | {
      type: "session";
      username: string;
    }
  | {
      type: "registered";
    }
  | {
      type: "password_reset";
    }
  | {
      type: "signed_out";
    }
  | {
      message: string;
      type: "error";
    };

/**
 * 帳號操作。密碼只出現在請求本文，禁止記錄或放入對話。
 */
export type AuthRequest =
  | {
      age: number;
      confirm_password: string;
      email: string;
      gender: Gender;
      password: string;
      phone: string;
      type: "register";
      username: string;
    }
  | {
      identifier: string;
      password: string;
      type: "login";
    }
  | {
      confirm_password: string;
      email: string;
      password: string;
      type: "reset_password";
      username: string;
    };

export type Gender = "female" | "male" | "other" | "undisclosed";

/**
 * 對話卡片（以 `kind` 區分）。
 */
export type Card =
  | {
      kind: "speech";
      text: string;
    }
  | {
      condition: string;
      /**
       * 例如「明日天氣」。
       */
      day_label: string;
      humidity_pct?: number | null;
      icon: string;
      kind: "weather";
      location: string;
      rain_pct?: number | null;
      summary: string;
      temp_c: number;
      wind_kmh?: number | null;
    }
  | {
      body: string;
      items?: InfoItem[] | null;
      kind: "info";
      summary?: string | null;
      title: string;
    }
  | {
      caption?: string | null;
      icon: QuickDoneIcon;
      kind: "quick_done";
      title: string;
      value: string;
    }
  | {
      attrs?: DeviceAttr[] | null;
      confirmed: boolean;
      device: string;
      device_icon: DeviceIcon;
      kind: "device";
      room: string;
      summary: string;
      unit?: string | null;
      value: string;
    }
  | {
      cancel_label: string;
      confirm_label: string;
      detail?: string | null;
      icon?: string | null;
      kind: "confirm";
      question: string;
      request_id: string;
      timeout_s: number;
    }
  | {
      cancellable: boolean;
      kind: "working";
      /**
       * 0–1；null → 不確定進度（不得假造百分比）。
       */
      progress: number | null;
      request_id: string;
      step: string;
      title: string;
    }
  | {
      actions: ErrorAction[];
      kind: "error";
      reason: string;
      request_id?: string | null;
      title: string;
    };

/**
 * 快速完成卡圖示。
 */
export type QuickDoneIcon = "alarm" | "check" | "timer" | "reminder";

/**
 * 設備圖示。
 */
export type DeviceIcon = "ac" | "light" | "fan" | "tv" | "generic";

/**
 * 失敗卡可用的動作。
 */
export type ErrorAction = "retry" | "cancel";

/**
 * 資訊卡的一列。
 */
export interface InfoItem {
  label: string;
  value: string;
}

/**
 * 設備卡的附加屬性。
 */
export interface DeviceAttr {
  icon: string;
  label: string;
}

/**
 * 客戶端 → agent 的 WebSocket 文字訊息。
 */
export type ClientMessage =
  | {
      capabilities: Capabilities;
      device_id: string;
      protocol: number;
      role: Role;
      screen?: Screen | null;
      type: "hello";
    }
  | {
      t: number;
      type: "ping";
    }
  | {
      text: string;
      type: "user_text";
    }
  | {
      action: UiAction;
      app_id?: string | null;
      request_id?: string | null;
      type: "ui_action";
    }
  | {
      channels: number;
      encoding: AudioEncoding;
      sample_rate: number;
      stream_id: string;
      type: "audio_start";
    }
  | {
      reason: AudioEndReason;
      stream_id: string;
      type: "audio_end";
    }
  | {
      type: "playback_done";
      utterance_id: string;
    };

/**
 * 客戶端角色。
 */
export type Role = "body" | "face" | "debug";

/**
 * 觸控語意動作。`open_app` 需帶 `app_id`。
 */
export type UiAction =
  "wake" | "cancel" | "confirm" | "reject" | "retry" | "dismiss" | "go_home" | "go_standby" | "open_app";

/**
 * 音訊編碼（目前只有 16-bit little-endian PCM）。
 */
export type AudioEncoding = "pcm_s16le";

/**
 * 語音結束原因。
 */
export type AudioEndReason = "vad" | "manual" | "timeout";

/**
 * 客戶端具備的裝置能力。
 */
export interface Capabilities {
  camera: boolean;
  mic: boolean;
  speaker: boolean;
  touch: boolean;
}

/**
 * 螢幕尺寸（CSS 像素）。
 */
export interface Screen {
  height: number;
  width: number;
}

/**
 * `GET /api/health` 回應。
 */
export interface HealthResponse {
  agent_version: string;
  model_online: boolean;
  ok: boolean;
  protocol: number;
}

export type ServiceProvider = "apple_music" | "google" | "netflix";

/**
 * 會員自己的設定。此回覆不進入裝置快照與對話紀錄。
 */
export interface MemberSettings {
  age: number;
  agent_version: string;
  email: string;
  gender: Gender;
  phone: string;
  protocol: number;
  services: ServiceAccount[];
  system_prompt: string;
  username: string;
}

/**
 * 備註只供本人辨識，並非平台授權。
 */
export interface ServiceAccount {
  note: string;
  provider: ServiceProvider;
}

/**
 * agent → 客戶端的 WebSocket 文字訊息。
 */
export type ServerMessage =
  | {
      agent_version: string;
      protocol: number;
      session_id: string;
      type: "welcome";
      ui: UiSnapshot;
    }
  | {
      type: "ui";
      ui: UiSnapshot;
    }
  | {
      t: number;
      type: "pong";
    }
  | {
      camera: boolean;
      camera_interval_ms?: number | null;
      mic: boolean;
      type: "capture";
    }
  | {
      text: string;
      type: "play_audio";
      url: string;
      utterance_id: string;
    }
  | {
      type: "stop_audio";
    }
  | {
      code: string;
      message: string;
      type: "error";
    };

/**
 * 底層畫面。
 */
export type Base =
  | {
      kind: "standby";
    }
  | {
      kind: "home";
    }
  | {
      app_id: string;
      kind: "app";
    };

/**
 * 對話階段。
 */
export type Phase = "idle" | "listening" | "thinking" | "responding" | "confirming" | "working" | "error" | "follow_up";

/**
 * 對話層呈現方式。
 */
export type Presentation = "hidden" | "expanded" | "compact";

/**
 * 畫面狀態快照；任何變更都整份推送。
 */
export interface UiSnapshot {
  base: Base;
  conversation: Conversation;
  status: Status;
}

/**
 * 對話層。
 */
export interface Conversation {
  card: Card | null;
  phase: Phase;
  presentation: Presentation;
  /**
   * 聆聽／思考時的字幕（使用者說的話）。
   */
  transcript: string | null;
}

/**
 * 狀態列資訊。
 */
export interface Status {
  agent_online: boolean;
  /**
   * model-server / 雲端模型可用。
   */
  model_online: boolean;
  /**
   * 待機畫面用的天氣，可為 null。
   */
  weather: WeatherStatus | null;
}

/**
 * 待機畫面的天氣摘要。
 */
export interface WeatherStatus {
  condition: string;
  /**
   * 語意圖示名稱，例如 `partly_cloudy`。
   */
  icon: string;
  temp_c: number;
}

export type SettingsChange =
  | {
      system_prompt: string;
      type: "set_prompt";
    }
  | {
      note: string;
      provider: ServiceProvider;
      type: "save_service";
    }
  | {
      provider: ServiceProvider;
      type: "remove_service";
    };

export type WakeAction =
  | {
      keyword: string;
      type: "set_keyword";
    }
  | {
      embedding: number[];
      name: string;
      slot: number;
      type: "enroll";
    }
  | {
      name: string;
      slot: number;
      type: "rename";
    }
  | {
      slot: number;
      type: "remove";
    }
  | {
      embedding?: number[] | null;
      keyword: string;
      type: "verify";
    };

/**
 * 所有變更與比對必須基於最新版本，避免多台裝置互相覆寫。
 */
export interface WakeRequest {
  action: WakeAction;
  revision: number;
}

/**
 * 喚醒設定只公開聲紋的名稱與位置，不回傳聲紋向量。
 */
export interface WakeSettings {
  keyword: string;
  /**
   * 僅在比對時回傳。只控制免持喚醒，不能用來登入。
   */
  matched?: boolean | null;
  prints: VoiceSlot[];
  revision: number;
}

export interface VoiceSlot {
  name: string;
  slot: number;
}
