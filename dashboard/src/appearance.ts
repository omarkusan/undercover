// The dashboard's appearance, light, dark or the same as the computer, which
// each browser remembers. It's the one setting kept in the browser.
export type Appearance = "light" | "dark" | "system";

const KEY = "undercover-appearance";

export function savedAppearance(): Appearance {
  const saved = localStorage.getItem(KEY);
  return saved === "light" || saved === "dark" ? saved : "system";
}

/** Show the page in an appearance, by an attribute the styles follow. */
export function applyAppearance(appearance: Appearance) {
  if (appearance === "system") {
    delete document.documentElement.dataset.theme;
  } else {
    document.documentElement.dataset.theme = appearance;
  }
}

export function saveAppearance(appearance: Appearance) {
  if (appearance === "system") localStorage.removeItem(KEY);
  else localStorage.setItem(KEY, appearance);
  applyAppearance(appearance);
}
