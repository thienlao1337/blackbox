import { IS_DEMO } from "../data";

interface Props {
  dark: boolean;
  onToggleTheme: () => void;
}

/** Top app bar: brand, data source, and the light/dark switch. */
export function Casing({ dark, onToggleTheme }: Props) {
  return (
    <header className="casing">
      <div className="casing-in">
        <div className="logo">
          <span className="logo-tile" aria-hidden="true">
            <svg viewBox="0 0 24 24">
              <path d="M2 13h4.5l2-5.5 3.5 10 2-4.5H22" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
          <span className="brand-text">
            <span className="wordmark">blackbox</span>
            <span className="plate">Flight recorder for LLM agents</span>
          </span>
        </div>
        <span className={`source ${IS_DEMO ? "" : "live"}`}>
          <i aria-hidden="true" />
          {IS_DEMO ? "Demo recordings" : "Live collector"}
        </span>
        <button className="switch" type="button" aria-pressed={dark} onClick={onToggleTheme} aria-label="Dark theme">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            {dark ? (
              <path d="M12 3a9 9 0 1 0 9 9c0-.46-.04-.92-.1-1.36a5.39 5.39 0 0 1-4.4 2.26 5.4 5.4 0 0 1-3.14-9.8A9.4 9.4 0 0 0 12 3Z" fill="currentColor" />
            ) : (
              <path d="M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10ZM2 13h2a1 1 0 0 0 0-2H2a1 1 0 0 0 0 2Zm18 0h2a1 1 0 0 0 0-2h-2a1 1 0 0 0 0 2ZM11 2v2a1 1 0 0 0 2 0V2a1 1 0 0 0-2 0Zm0 18v2a1 1 0 0 0 2 0v-2a1 1 0 0 0-2 0ZM5.99 4.58a1 1 0 0 0-1.41 1.41l1.06 1.06a1 1 0 0 0 1.41-1.41L5.99 4.58Zm12.37 12.37a1 1 0 0 0-1.41 1.41l1.06 1.06a1 1 0 0 0 1.41-1.41l-1.06-1.06Zm1.06-10.96a1 1 0 0 0-1.41-1.41l-1.06 1.06a1 1 0 0 0 1.41 1.41l1.06-1.06ZM7.05 18.36a1 1 0 0 0-1.41-1.41l-1.06 1.06a1 1 0 0 0 1.41 1.41l1.06-1.06Z" fill="currentColor" />
            )}
          </svg>
        </button>
      </div>
    </header>
  );
}
