import { describe, expect, it } from "vitest";

import { EMPTY, THIS_YEAR_BE, check } from "./registration";

const valid = { ...EMPTY, sex_at_birth: "male", gender_identity: "man" };

describe("registration form rules", () => {
  it("accepts a form with only the required choices", () => {
    expect(check(valid)).toEqual({});
  });

  it("catches a Christian-era year typed as the birth year (D42)", () => {
    const errors = check({ ...valid, birth_day: "12", birth_month: "8", birth_year_be: "1995" });
    expect(errors.birth_year_be?.[0]).toContain("พ.ศ.");
  });

  it("asks for the whole birth date or none of it", () => {
    expect(check({ ...valid, birth_year_be: "2540" }).birth_year_be).toBeDefined();
    expect(check({ ...valid, birth_day: "1", birth_month: "1", birth_year_be: "2540" })).toEqual({});
  });

  it("rejects dates that do not exist or are in the future", () => {
    expect(check({ ...valid, birth_day: "31", birth_month: "2", birth_year_be: "2540" }).birth_day).toBeDefined();
    expect(check({ ...valid, birth_day: "1", birth_month: "1", birth_year_be: String(THIS_YEAR_BE + 1) }).birth_year_be).toBeDefined();
  });

  it("checks the ID has 13 digits and the phone looks like a number", () => {
    expect(check({ ...valid, national_id: "12345" }).national_id).toBeDefined();
    expect(check({ ...valid, national_id: "1-2345-67890-12-3" }).national_id).toBeUndefined();
    expect(check({ ...valid, phone: "abc" }).phone).toBeDefined();
  });

  it("requires sex at birth and gender identity as separate answers", () => {
    const errors = check(EMPTY);
    expect(errors.sex_at_birth).toBeDefined();
    expect(errors.gender_identity).toBeDefined();
  });
});
