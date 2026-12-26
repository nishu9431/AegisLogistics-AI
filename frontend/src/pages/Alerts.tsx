import { useState } from "react";
import { useSearchParams } from "react-router";
import { api, ask } from "../api/client";
import { useAdvice, useMeta, type Advice, type Status } from "../api/queries";
import { useSession } from "../auth/session";
import { Decide, NoticeBox, type Notice } from "../components/Decide";
import { Evidence } from "../components/Evidence";
import { Empty, Loaded } from "../components/Loaded";
import { lightButton } from "../components/Message";
import { Pick } from "../components/Pick";
import { Severity } from "../components/Severity";
import { formatMoment } from "../format";

const STATUS: [string, string][] = [["open", "Open"], ["accepted", "Accepted"], ["rejected", "Rejected"]];
const LEVELS: [string, string][] = [["critical", "Critical"], ["warning", "Warning"], ["info", "Information"]];
const KINDS: [string, string][] = [
  ["shortage", "Shortage"], ["replenish", "Send supplies"], ["demand_rise", "Rising demand"],
  ["capacity", "Transport limits"], ["weather", "Weather and roads"],
];
const kindName = (kind: string) => KINDS.find(([code]) => code === kind)?.[1] ?? kind;
const PAGE = 20;

const FINAL = "Your name and the time are saved, and it cannot be changed later. Nothing is sent automatically.";

function DecideAlert({ advice, onDone }: { advice: Advice; onDone: (notice: Notice) => void }) {
  return (
    <Decide
      choices={[
        { value: "accepted", label: "Accept", question: `Accept this? ${FINAL}` },
        { value: "rejected", label: "Reject", question: `Reject this? ${FINAL}` },
      ]}
      save={async (decision) => {
        const saved = await ask(
          api.POST("/api/recommendations/{advice_id}/decision", { params: { path: { advice_id: advice.id } }, body: { decision } }),
        );
        return `${saved.status === "accepted" ? "Accepted" : "Rejected"}: ${saved.message}`;
      }}
      refresh={["advice", "summary"]}
      onDone={onDone}
    />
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
      {user?.role === "planner" && advice.status === "open" && <DecideAlert advice={advice} onDone={onDone} />}
    </li>
  );
}

export function Alerts() {
  const { user } = useSession();
  const [params, setParams] = useSearchParams(); // filters live in the address, so they can be linked and survive a reload
  const [notice, setNotice] = useState<Notice | null>(null);
  const [shown, setShown] = useState(PAGE);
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

      <NoticeBox notice={notice} />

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
                  <button type="button" className={`${lightButton} mt-4 w-full`} onClick={() => setShown(shown + PAGE)}>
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
