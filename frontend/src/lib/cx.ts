/** Join class names, skipping falsy values (CSS-module lookups may be undefined under strict typing). */
export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}
