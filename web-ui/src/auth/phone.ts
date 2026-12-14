import { getCountries, getCountryCallingCode, parsePhoneNumberFromString, type CountryCode } from "libphonenumber-js";

const names = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames(["zh-TW"], { type: "region" }) : null;
const favorites: CountryCode[] = ["TW", "HK", "MO", "CN", "JP", "KR", "US", "CA", "SG", "MY", "AU", "GB"];
export const countries = [...favorites, ...getCountries().filter((c) => !favorites.includes(c))].map((code) => ({
  code, label: (names?.of(code) ?? code) + " +" + getCountryCallingCode(code),
}));

export function phoneNumber(raw: string, country: CountryCode) {
  const text = raw.normalize("NFKC").trim();
  if (!/^\+?[\d ()-]+$/.test(text)) return null;
  const phone = parsePhoneNumberFromString(text, { defaultCountry: country, extract: false });
  return phone?.isValid() ? phone.number : null;
}

export function looksLikePhone(text: string) {
  return /^[+\d(][\d ()-]*$/.test(text.normalize("NFKC").trim());
}

export function loginId(text: string, country: CountryCode) {
  return looksLikePhone(text) ? phoneNumber(text, country) : text.trim();
}
