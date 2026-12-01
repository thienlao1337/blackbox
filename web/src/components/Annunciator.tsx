import { LAMPS, type FindingCode, type Severity } from "../types";

interface Props {
  /** lit lamps: code -> severity and an optional count */
  lit: Map<FindingCode, { severity: Severity; count?: number }>;
  active?: FindingCode | null;
  onPress?: (code: FindingCode) => void;
  label: string;
}

/** A cockpit annunciator panel: every failure mode has a fixed position, lit or dark. */
export function Annunciator({ lit, active = null, onPress, label }: Props) {
  return (
    <div className="annunciator" role="group" aria-label={label}>
      {LAMPS.map(({ code, label: text, hint }) => {
        const state = lit.get(code);
        const cls = `lamp ${state ? state.severity : ""} ${onPress ? "" : "static"}`;
        return (
          <button
            key={code}
            type="button"
            className={cls}
            title={hint}
            aria-pressed={onPress ? active === code : undefined}
            disabled={!onPress || !state}
            onClick={() => onPress?.(code)}
          >
            {text}
            {state?.count !== undefined && <span className="n">{state.count} runs</span>}
          </button>
        );
      })}
    </div>
  );
}
