import { describe, expect, it } from "vitest";
import { countries, loginId, phoneNumber } from "./phone";

describe("登入與手機國碼", () => {
  it("支援多國本地格式與完整國際號碼", () => {
    expect(countries.length).toBeGreaterThan(200);
    expect(phoneNumber("0912 345 678", "TW")).toBe("+886912345678");
    expect(phoneNumber("０９１２３４５６７８", "TW")).toBe("+886912345678");
    expect(loginId("+886 912-345-678", "US")).toBe("+886912345678");
    expect(loginId("(415) 555-2671", "US")).toBe("+14155552671");
    expect(loginId("090-1234-5678", "JP")).toBe("+819012345678");
  });
  it("保留帳號、數字開頭的信箱，拒絕不完整或混入文字的手機", () => {
    expect(loginId(" User_01 ", "TW")).toBe("User_01");
    expect(loginId("0912@example.org", "TW")).toBe("0912@example.org");
    expect(phoneNumber("手機 0912345678", "TW")).toBeNull();
    expect(loginId("+9", "TW")).toBeNull();
  });
});
