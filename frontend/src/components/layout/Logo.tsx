import s from "./layout.module.css";

/** NEXUS mark: two connected nodes forming an N (signals -> evidence -> decision). */
export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false">
      <rect width="32" height="32" rx="6" fill="currentColor" className={s.logoTile} />
      <path d="M10 22V10l12 12V10" fill="none" stroke="#FFFFFF" strokeWidth="2.4" strokeLinecap="round"
            strokeLinejoin="round" />
      <circle cx="10" cy="10" r="2.6" fill="#287F83" />
      <circle cx="22" cy="22" r="2.6" fill="#287F83" />
    </svg>
  );
}

export function Wordmark({ inverse = false, compact = false }: { inverse?: boolean; compact?: boolean }) {
  return (
    <span className={inverse ? s.wordmarkInverse : s.wordmark}>
      <LogoMark />
      {!compact && (
        <span className={s.wordmarkText}>
          <span className={s.wordmarkName}>NEXUS</span>
          <span className={s.wordmarkSub}>Supply Chain Intelligence</span>
        </span>
      )}
    </span>
  );
}
