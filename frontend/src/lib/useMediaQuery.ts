import { useEffect, useState } from "react";

/**
 * True while the media query matches. Used where a narrow screen needs a different structure (cards instead of a
 * table, a drawer instead of a side pane), not just different CSS. Without matchMedia (tests, old browsers) it
 * reports false, i.e. the desktop layout.
 */
export function useMediaQuery(query: string): boolean {
  const get = () => typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(query).matches;
  const [matches, setMatches] = useState(get);
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mql = window.matchMedia(query);
    const onChange = () => setMatches(mql.matches);
    onChange();
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, [query]);
  return matches;
}
