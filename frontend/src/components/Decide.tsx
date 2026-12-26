/** A final decision in two clicks: choose, then confirm. Draw it only for planners; the server checks the role again. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { buttonStyle, lightButton } from "./Message";

export type Notice = { good: boolean; text: string };
export type Choice<D> = { value: D; label: string; question: string };

export function Decide<D extends string>({ choices, save, refresh, onDone }: {
  choices: Choice<D>[];
  save: (decision: D) => Promise<string>; // returns the message to show
  refresh: string[]; // query names to load again afterwards
  onDone: (notice: Notice) => void;
}) {
  const cache = useQueryClient();
  const [choice, setChoice] = useState<Choice<D> | null>(null); // chosen, waiting for confirmation
  const saving = useMutation({
    mutationFn: save,
    onSuccess: (text) => onDone({ good: true, text }),
    onError: (error) => {
      const unsure = error instanceof ApiError && (error.status === 0 || error.status >= 500);
      onDone({ good: false, text: error.message + (unsure ? " It is not certain that this was saved. Check before trying again." : "") });
      setChoice(null);
      if (error instanceof ApiError && error.status === 403) void cache.invalidateQueries({ queryKey: ["me"] }); // the role has changed
    },
    // Load the data again, also after an error: someone else may have decided first.
    onSettled: () => Promise.all(refresh.map((name) => cache.invalidateQueries({ queryKey: [name] }))),
  });
  const busy = saving.isPending;

  if (!choice)
    return (
      <div className="mt-3 flex flex-wrap gap-2">
        {choices.map((c) => <button key={c.value} type="button" className={lightButton} onClick={() => setChoice(c)}>{c.label}</button>)}
      </div>
    );
  return (
    <div role="group" aria-label="Confirm your decision" className="mt-3 rounded-md border border-line p-3">
      <p className="text-sm">{choice.question}</p>
      <div className="mt-2 flex gap-2">
        <button type="button" autoFocus className={`${buttonStyle} text-sm`} disabled={busy}
          onClick={() => saving.mutate(choice.value, { onSuccess: () => setChoice(null) })}>
          {busy ? "Saving…" : `Yes, ${choice.label.toLowerCase()}`}
        </button>
        <button type="button" className={lightButton} disabled={busy} onClick={() => setChoice(null)}>Cancel</button>
      </div>
    </div>
  );
}

/** The result of a decision. It takes the keyboard position, because the button that was pressed is gone. */
export function NoticeBox({ notice }: { notice: Notice | null }) {
  const box = useRef<HTMLParagraphElement>(null);
  useEffect(() => box.current?.focus(), [notice]);
  if (!notice) return null;
  return (
    <p ref={box} tabIndex={-1} role={notice.good ? "status" : "alert"}
      className={`mt-4 rounded-md p-3 text-sm ${notice.good ? "bg-brand-soft" : "bg-danger-soft text-danger"}`}>
      {notice.text}
    </p>
  );
}
