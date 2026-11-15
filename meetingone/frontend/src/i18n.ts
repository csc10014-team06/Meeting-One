// Language: Vietnamese (default, the demo language) or English. The choice is kept in localStorage and applied by
// reloading the page, so strings computed at load time (Zod messages, nav labels) are always in the right language.
import { en } from "./strings.en";
import { vi, type Strings } from "./strings.vi";

export type Lang = "vi" | "en";
const KEY = "mo_lang";

function stored(): Lang {
  try {
    return localStorage.getItem(KEY) === "en" ? "en" : "vi";
  } catch {
    return "vi";
  }
}

export const lang: Lang = stored();
export const t: Strings = lang === "en" ? en : vi;
/** BCP 47 locale for dates and numbers. */
export const locale = lang === "en" ? "en-US" : "vi-VN";

if (typeof document !== "undefined") document.documentElement.lang = lang;

export function setLang(next: Lang): void {
  if (next === lang) return;
  try {
    localStorage.setItem(KEY, next);
  } catch {
    /* private mode: the switch lasts until reload only */
  }
  window.location.reload();
}
