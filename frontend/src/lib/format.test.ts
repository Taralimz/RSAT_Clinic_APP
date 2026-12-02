import { describe, expect, it } from "vitest";

import { thdate, waited } from "./format";

describe("Thai dates", () => {
  it("shows Buddhist-era dates in Bangkok time", () => {
    expect(thdate("2026-12-02")).toBe("02/12/2569");
    expect(thdate("2026-12-02", "long")).toBe("2 ธ.ค. 2569");
    // 18:30 UTC is already the next morning in Bangkok.
    expect(thdate("2026-12-02T18:30:00Z", "datetime")).toBe("03/12/2569 01:30");
    expect(thdate(null)).toBe("");
  });
});

describe("waiting time", () => {
  const now = Date.parse("2026-12-02T10:00:00Z");
  it("is short Thai text", () => {
    expect(waited("2026-12-02T09:59:30Z", now)).toBe("ไม่ถึง 1 นาที");
    expect(waited("2026-12-02T09:35:00Z", now)).toBe("25 นาที");
    expect(waited("2026-12-02T07:55:00Z", now)).toBe("2 ชม. 5 นาที");
    expect(waited("2026-11-29T10:00:00Z", now)).toBe("3 วัน");
  });
});
