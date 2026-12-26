import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { ApiError, api, ask } from "../api/client";
import { useAdvice, useMeta, type Advice, type Status } from "../api/queries";
import { useSession } from "../auth/session";
import { Evidence } from "../components/Evidence";
import { Empty, Loaded } from "../components/Loaded";
import { buttonStyle } from "../components/Message";
import { Severity } from "../components/Severity";
import { formatMoment } from "../format";

type Choice = "accepted" | "rejected";
type Notice = { good: boolean; text: string };

const STATUS: [string, string][] = [["open", "Open"], ["accepted", "Accepted"], ["rejected", "Rejected"]];
const LEVELS: [string, string][] = [["critical", "Critical"], ["warning", "Warning"], ["info", "Information"]];
const KINDS: [string, string][] = [
  ["shortage", "Shortage"], ["replenish", "Send supplies"], ["demand_rise", "Rising demand"],
  ["capacity", "Transport limits"], ["weather", "Weather and roads"],
];
const kindName = (kind: string) => KINDS.find(([code]) => code === kind)?.[1] ?? kind;
const PAGE = 20;
const light = "rounded-md border border-line bg-card px-3 py-1.5 text-sm font-medium hover:bg-page disabled:opacity-60";

function Pick({ label, value, options, all, onChange }: {
  label: string; value: string; options: [string, string][]; all?: string; onChange: (value: string) => void;
}) {
  return (
    <label className="block text-sm font-medium">
      {label}
      <select
        className="mt-1 block w-full rounded-md border border-line bg-card px-2 py-2 font-normal"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {all && <option value="">{all}</option>}
        {options.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
      </select>
    </label>
  );
}

/** Accept and reject, only drawn for planners. The server checks the role again. */
function Decide({ advice, onDone }: { advice: Advice; onDone: (notice: Notice) => void }) {
  const cache = useQueryClient();
  const [choice, setChoice] = useState<Choice | null>(null); // chosen, waiting for confirmation
  const save = useMutation({
    mutationFn: (decision: Choice) =>
      ask(api.POST("/api/recommendations/{advice_id}/decision", { params: { path: { advice_id: advice.id } }, body: { decision } })),
    onSuccess: (saved) => onDone({ good: true, text: `${saved.status === "accepted" ? "Accepted" : "Rejected"}: ${saved.message}` }),
    onError: (error) => {
      const unsure = error instanceof ApiError && (error.status === 0 || error.status >= 500);
      onDone({ good: false, text: error.message + (unsure ? " It is not certain that your decision was saved. Check the list before trying again." : "") });
      setChoice(null);
      if (error instanceof ApiError && error.status === 403) void cache.invalidateQueries({ queryKey: ["me"] }); // the role has changed
    },
    // Load the list and the dashboard numbers again, also after an error: someone else may have decided first.
    onSettled: () => Promise.all([
      cache.invalidateQueries({ queryKey: ["advice"] }),
      cache.invalidateQueries({ queryKey: ["summary"] }),
    ]),
  });
  const busy = save.isPending || save.isSuccess;

  if (!choice)
    return (
      <div className="mt-3 flex gap-2">
        <button type="button" className={light} onClick={() => setChoice("accepted")}>Accept</button>
        <button type="button" className={light} onClick={() => setChoice("rejected")}>Reject</button>
      </div>
    );
  return (
    <div role="group" aria-label="Confirm your decision" className="mt-3 rounded-md border border-line p-3">
      <p className="text-sm">
        {choice === "accepted" ? "Accept" : "Reject"} this? Your name and the time are saved, and it cannot be changed later. Nothing is sent automatically.
      </p>
      <div className="mt-2 flex gap-2">
        <button type="button" autoFocus className={`${buttonStyle} text-sm`} disabled={busy} onClick={() => save.mutate(choice)}>
          {busy ? "Saving…" : choice === "accepted" ? "Yes, accept" : "Yes, reject"}
        </button>
        <button type="button" className={light} disabled={busy} onClick={() => setChoice(null)}>Cancel</button>
      </div>
    </div>
  );
}

function Card({ advice, siteName, onDone }: { advice: Advice; siteName: string | null; onDone: (notice: Notice) => void }) {
  const { user } = useSession();
  const about = [kindName(advice.kind), siteName, advice.road && `Road ${advice.road}`, advice.plan_id && `Plan ${advice.plan_id}`];
  return (
    <li className="rounded-lg border border-line bg-card p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Severity level={advice.severity} />
        <span className="text-sm text-muted">{about.filter(Boolean).join(" · ")}</span>
      </div>
      <h2 className="mt-2 font-medium">{advice.message}</h2>
      <Evidence facts={advice.evidence} />
      <p className="mt-2 text-xs text-muted">
        Made {formatMoment(advice.created_at)}{advice.model && ` with model ${advice.model_id} (${advice.model.replaceAll("_", " ")})`}
      </p>
      {advice.decided_at && (
        <p className="mt-2 text-sm">
          {advice.status === "accepted" ? "Accepted" : "Rejected"} by {advice.decided_by ?? "an unknown user"}, {formatMoment(advice.decided_at)}
        </p>
      )}
      {user?.role === "planner" && advice.status === "open" && <Decide advice={advice} onDone={onDone} />}
    </li>
  );
}

export function Alerts() {
  const { user } = useSession();
  const [params, setParams] = useSearchParams(); // filters live in the address, so they can be linked and survive a reload
  const [notice, setNotice] = useState<Notice | null>(null);
  const [shown, setShown] = useState(PAGE);
  const noticeBox = useRef<HTMLParagraphElement>(null);
  const meta = useMeta();

  const get = (name: string) => params.get(name) ?? "";
  const status = (STATUS.some(([code]) => code === get("status")) ? get("status") : "open") as Status;
  const [severity, kind, site, supply] = [get("severity"), get("kind"), get("site"), get("supply")];
  const filtered = Boolean(severity || kind || site || supply);
  const advice = useAdvice(status);

  function change(name: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next, { replace: true });
    setShown(PAGE);
  }
  function clear() {
    setParams(status === "open" ? {} : { status }, { replace: true });
    setShown(PAGE);
  }

  // The card that was decided disappears, so move the keyboard position to the message about it.
  useEffect(() => noticeBox.current?.focus(), [notice]);

  const sites = meta.data?.sites ?? [];
  const siteName = (code: string | null) => sites.find((s) => s.code === code)?.name ?? code;

  return (
    <div className="max-w-5xl">
      <h1 className="text-2xl font-semibold">Alerts</h1>
      <p className="mt-1 text-muted">
        Warnings and advice, most serious first.{" "}
        {user?.role === "planner" ? "You can accept or reject open ones." : "Only planners can accept or reject them."}
      </p>

      <fieldset className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <legend className="sr-only">Filters</legend>
        <Pick label="Status" value={status} options={STATUS} onChange={(v) => change("status", v)} />
        <Pick label="Level" value={severity} all="All levels" options={LEVELS} onChange={(v) => change("severity", v)} />
        <Pick label="Type" value={kind} all="All types" options={KINDS} onChange={(v) => change("kind", v)} />
        <Pick label="Site" value={site} all="All sites" onChange={(v) => change("site", v)}
          options={sites.filter((s) => s.kind === "forward").map((s) => [s.code, s.name])} />
        <Pick label="Supply" value={supply} all="All supplies" onChange={(v) => change("supply", v)}
          options={(meta.data?.categories ?? []).map((c) => [c.code, c.name])} />
      </fieldset>

      {notice && (
        <p
          ref={noticeBox}
          tabIndex={-1}
          role={notice.good ? "status" : "alert"}
          className={`mt-4 rounded-md p-3 text-sm ${notice.good ? "bg-brand-soft" : "bg-danger-soft text-danger"}`}
        >
          {notice.text}
        </p>
      )}

      <div className="mt-5">
        <Loaded query={advice} what="the alerts">
          {(all) => {
            const rows = all.filter((a) =>
              (!severity || a.severity === severity) && (!kind || a.kind === kind) && (!site || a.site === site) && (!supply || a.category === supply));
            if (!all.length) return <Empty title={`There are no ${status} alerts`} />;
            if (!rows.length)
              return (
                <Empty title="No alerts match these filters">
                  <button type="button" className="font-medium text-brand underline" onClick={clear}>Clear filters</button>
                </Empty>
              );
            return (
              <>
                <p className="mb-3 text-sm text-muted">
                  {filtered ? `${rows.length} of ${all.length}` : all.length} {status} alerts
                  {filtered && <> · <button type="button" className="font-medium text-brand underline" onClick={clear}>Clear filters</button></>}
                </p>
                <ul className="space-y-4">
                  {rows.slice(0, shown).map((a) => <Card key={a.id} advice={a} siteName={siteName(a.site)} onDone={setNotice} />)}
                </ul>
                {rows.length > shown && (
                  <button type="button" className={`${light} mt-4 w-full`} onClick={() => setShown(shown + PAGE)}>
                    Show more ({rows.length - shown} left)
                  </button>
                )}
              </>
            );
          }}
        </Loaded>
      </div>
    </div>
  );
}
