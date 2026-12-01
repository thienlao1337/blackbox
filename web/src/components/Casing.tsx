import { IS_DEMO } from "../data";

interface Props {
  dark: boolean;
  onToggleTheme: () => void;
}

/** The recorder's casing: brand, data source, and the panel-light switch. */
export function Casing({ dark, onToggleTheme }: Props) {
  return (
    <header className="casing">
      <div className="casing-in">
        <span className="rivet" aria-hidden="true" />
        <div className="logo">
          <svg viewBox="0 0 38 30" aria-hidden="true">
            <rect x="1" y="1" width="36" height="28" rx="3" fill="none" stroke="currentColor" strokeWidth="2.2" />
            <path d="M5 16h7l3-8 5 14 3-6h10" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinejoin="round" />
          </svg>
          <span className="wordmark">BLACKBOX</span>
          <span className="plate">Flight recorder · LLM agents</span>
        </div>
        <span className="plate solid">Do not open</span>
        <span className={`source ${IS_DEMO ? "" : "live"}`}>
          <i aria-hidden="true" />
          {IS_DEMO ? "DEMO RECORDINGS" : "LIVE COLLECTOR"}
        </span>
        <button className="switch" type="button" aria-pressed={dark} onClick={onToggleTheme} aria-label="Switch panel lights">
          DAY
          <span className="track" aria-hidden="true">
            <span className="knob" />
          </span>
          NIGHT
        </button>
        <span className="rivet" aria-hidden="true" />
      </div>
    </header>
  );
}
