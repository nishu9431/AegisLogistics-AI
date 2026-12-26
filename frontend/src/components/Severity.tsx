import type { Advice } from "../api/queries";

const LOOK: Record<Advice["severity"], { icon: string; colour: string; word: string }> = {
  critical: { icon: "◆", colour: "text-critical", word: "Critical" },
  warning: { icon: "▲", colour: "text-warning", word: "Warning" },
  info: { icon: "●", colour: "text-brand", word: "Information" },
};

/** Icon, colour and word together, so nobody has to rely on colour. */
export function Severity({ level }: { level: Advice["severity"] }) {
  const { icon, colour, word } = LOOK[level];
  return (
    <span className="inline-flex items-center gap-1.5 text-sm font-medium whitespace-nowrap">
      <span aria-hidden="true" className={colour}>{icon}</span>
      {word}
    </span>
  );
}
