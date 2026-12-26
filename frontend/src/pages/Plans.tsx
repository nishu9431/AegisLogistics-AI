import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, ask } from "../api/client";
import { STRATEGY, firstPlan, useJob, useMeta, usePlan, usePlans, type Plan, type PlanDetail } from "../api/queries";
import { useSession } from "../auth/session";
import { Decide, NoticeBox, type Choice, type Notice } from "../components/Decide";
import { Empty, Loaded } from "../components/Loaded";
import { formatDay, formatMoment, formatNumber, formatPercent } from "../format";

const STATUS: Record<Plan["status"], string> = { proposed: "Proposed", approved: "✓ Approved", rejected: "✕ Rejected" };

/** Start a calculation (planners) and follow it (everyone). */
function Calculation({ onDone }: { onDone: (notice: Notice | null) => void }) {
  const { user } = useSession();
  const cache = useQueryClient();
  const job = useJob();
  const now = job.data;
  const before = useRef(now);

  useEffect(() => {
    if (before.current?.status === "running" && now?.status !== "running") {
      // Finished: everything that depends on the plans has changed.
      for (const name of ["plans", "plan", "map", "advice", "summary", "inventory", "forecast"]) void cache.invalidateQueries({ queryKey: [name] });
      // Remove "has started", or explain why there is no result.
      onDone(now ? null : { good: false, text: "The server was restarted, so the result of the calculation is not known. Check the plans below." });
    }
    before.current = now;
  }, [now, cache, onDone]);

  return (
    <section aria-label="Calculation" className="mt-5 rounded-lg border border-line bg-card p-4 text-sm">
      {job.error && <p role="alert" className="text-danger">The state of the calculation is not known. {job.error.message}</p>}
      {now?.status === "running" && (
        <p role="status" className="font-medium">
          <span aria-hidden="true" className="mr-2 inline-block size-2 rounded-full bg-brand motion-safe:animate-pulse" />
          {now.kind === "plan" ? "Calculating new plans…" : "Training the model and calculating new plans…"} Started {formatMoment(now.started_at)} by {now.started_by}.
        </p>
      )}
      {now?.status === "done" && <p role="status">New plans were calculated {now.finished_at && formatMoment(now.finished_at)}.</p>}
      {now?.status === "failed" && <p role="alert" className="text-danger">The calculation failed. {now.message}</p>}
      {!now && !job.error && <p>The plans below use the newest stock, forecasts and road reports in the database.</p>}
      {user?.role === "planner" && now?.status !== "running" && (
        <Decide
          choices={[{ value: "plan", label: "Calculate new plans", question: "Calculate new plans? Open alerts and undecided plans are replaced. Decided ones are kept." }]}
          save={async () => {
            cache.setQueryData(["job"], await ask(api.POST("/api/jobs/plan")));
            return "The calculation has started. You can leave this page; it continues on the server.";
          }}
          refresh={["job"]}
          onDone={onDone}
        />
      )}
    </section>
  );
}

function Card({ plan, chosen, onChoose }: { plan: Plan; chosen: boolean; onChoose: () => void }) {
  const facts: [string, string][] = [
    ["Cost", formatNumber(Math.round(plan.cost))],
    ["Expected days without a supply", plan.expected_lost_supply_days === null ? "Not known" : formatNumber(plan.expected_lost_supply_days, 2)],
    ["Trucks", formatNumber(plan.trips)],
    ["Load", `${formatNumber(plan.tonnes)} t`],
    ["Likely needs not sent", formatNumber(plan.unmet_supplies)],
  ];
  return (
    <li className={`rounded-lg border bg-card p-4 ${chosen ? "border-brand ring-1 ring-brand" : "border-line"}`}>
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="font-semibold">{STRATEGY[plan.strategy]}</h2>
        <span className={`text-sm ${plan.status === "approved" ? "font-semibold text-brand-dark" : "text-muted"}`}>{STATUS[plan.status]}</span>
      </div>
      <p className="text-xs text-muted">Plan {plan.id}</p>
      <dl className="mt-3 space-y-1 text-sm">
        {facts.map(([label, value]) => (
          <div key={label} className="flex justify-between gap-3">
            <dt className="text-muted">{label}</dt>
            <dd className="font-medium tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      <button type="button" aria-pressed={chosen} onClick={onChoose}
        className="mt-3 w-full rounded-md border border-line px-3 py-1.5 text-sm font-medium hover:bg-page aria-pressed:bg-brand-soft">
        {chosen ? "Shown below" : "Show details"}
      </button>
    </li>
  );
}

function Trucks({ plan }: { plan: PlanDetail }) {
  const meta = useMeta();
  const siteName = (code: string) => meta.data?.sites.find((s) => s.code === code)?.name ?? code;
  const supplyName = (code: string) => (meta.data?.categories.find((c) => c.code === code)?.name ?? code).toLowerCase();
  if (!plan.trips_detail.length) return <Empty title="This plan sends no trucks" />;
  const depots = [...new Set(plan.trips_detail.map((t) => t.route[0]!))];
  return depots.map((depot) => {
    const trucks = plan.trips_detail.filter((t) => t.route[0] === depot);
    const tonnes = trucks.reduce((sum, t) => sum + t.load_kg, 0) / 1000;
    return (
      <details key={depot} open className="mt-4 rounded-lg border border-line bg-card">
        <summary className="cursor-pointer px-4 py-3 font-medium">
          From {siteName(depot)}: {trucks.length} {trucks.length === 1 ? "truck" : "trucks"}, {formatNumber(tonnes)} t
        </summary>
        <ul>
          {trucks.map((t) => {
            const stops = new Set(t.deliveries?.map((d) => d.site)).size;
            return (
              <li key={t.id} className="grid gap-x-6 gap-y-1 border-t border-line px-4 py-3 text-sm md:grid-cols-[1fr_1.3fr_2fr]">
                <div>
                  <p className="font-medium">{t.vehicle}</p>
                  <p className="text-muted">{formatNumber(t.load_kg)} of {formatNumber(t.capacity_kg)} kg ({formatPercent(t.load_kg / t.capacity_kg)})</p>
                </div>
                <div>
                  <p>{t.route.map(siteName).join(" → ")}</p>
                  <p className="text-muted">{formatNumber(t.km)} km</p>
                </div>
                <ul>
                  {t.deliveries?.map((d) => (
                    <li key={d.site + d.category}>
                      {formatNumber(d.quantity)} {d.unit} of {supplyName(d.category)}{stops > 1 && ` to ${d.site_name}`}
                    </li>
                  )) ?? <li className="text-muted">No deliveries</li>}
                </ul>
              </li>
            );
          })}
        </ul>
      </details>
    );
  });
}

function Detail({ plan, approved, onDone }: { plan: Plan; approved: Plan | undefined; onDone: (notice: Notice) => void }) {
  const { user } = useSession();
  const name = `${STRATEGY[plan.strategy]} plan (${plan.id})`;
  const final = "Your name and the time are saved, and it cannot be changed later.";
  const choices: Choice<"approved" | "rejected">[] = [
    { value: "rejected", label: "Reject", question: `Reject the ${name}? ${final}` },
  ];
  if (!approved)
    choices.unshift({ value: "approved", label: "Approve", question: `Approve the ${name} for ${formatDay(plan.plan_day)}? Only one plan per day can be approved. ${final} No trucks are sent automatically.` });

  return (
    <section aria-labelledby="detail" className="mt-8">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="detail" className="text-lg font-semibold">{name}</h2>
        <Link to={`/map?plan=${plan.id}`} className="text-sm font-medium text-brand underline">Show on the map</Link>
      </div>
      {plan.decided_at && (
        <p className="mt-1 text-sm">
          {plan.status === "approved" ? "Approved" : "Rejected"} by {plan.decided_by ?? "an unknown user"}, {formatMoment(plan.decided_at)}
        </p>
      )}
      {plan.status === "proposed" && approved && (
        <p className="mt-1 text-sm text-muted">Plan {approved.id} is already approved for this day, so this one cannot be approved.</p>
      )}
      {user?.role === "planner" && plan.status === "proposed" && (
        <Decide
          key={plan.id}
          choices={choices}
          save={async (decision) => {
            const saved = await ask(api.POST("/api/plans/{plan_id}/decision", { params: { path: { plan_id: plan.id } }, body: { decision } }));
            return `${saved.status === "approved" ? "Approved" : "Rejected"}: ${name}.`;
          }}
          refresh={["plans", "plan", "map", "summary"]}
          onDone={onDone}
        />
      )}
      <h3 className="mt-4 text-sm font-semibold">Limits that shaped this plan</h3>
      {plan.limits.length ? (
        <ul className="mt-1 list-disc pl-5 text-sm">{plan.limits.map((text) => <li key={text}>{text}</li>)}</ul>
      ) : (
        <p className="mt-1 text-sm text-muted">None</p>
      )}
      <Loaded query={usePlan(plan.id)} what="the trucks of this plan">
        {(full) => (
          <>
            {full.unmet.length > 0 && (
              <>
                <h3 className="mt-4 text-sm font-semibold">Likely needed, but not sent</h3>
                <ul className="mt-1 list-disc pl-5 text-sm">
                  {full.unmet.map((u) => <li key={u.site + u.category}>{u.site_name}: {formatNumber(u.quantity)} {u.unit} of {u.category}</li>)}
                </ul>
              </>
            )}
            <Trucks plan={full} />
          </>
        )}
      </Loaded>
    </section>
  );
}

export function Plans() {
  const { user } = useSession();
  const [params, setParams] = useSearchParams();
  const [notice, setNotice] = useState<Notice | null>(null);
  const wanted = Number(params.get("plan")) || null;

  return (
    <div className="max-w-6xl">
      <h1 className="text-2xl font-semibold">Delivery plans</h1>
      <p className="mt-1 text-muted">
        The system proposes plans. {user?.role === "planner" ? "You choose one." : "Only planners can approve or reject them."}
      </p>
      <Calculation onDone={setNotice} />
      <NoticeBox notice={notice} />
      <div className="mt-6">
        <Loaded query={usePlans()} what="the plans">
          {(plans) => {
            const chosen = plans.find((p) => p.id === wanted) ?? firstPlan(plans);
            if (!chosen) return <Empty title="There are no plans yet">A planner can calculate them.</Empty>;
            return (
              <>
                <p className="mb-3 text-sm">
                  Plans for <strong>{formatDay(chosen.plan_day)}</strong>, cheapest first. Cost is in invented units.
                  “Expected days without a supply” adds up all sites and supplies until the next delivery.
                </p>
                {wanted !== null && chosen.id !== wanted && (
                  <p role="status" className="mb-3 rounded-md bg-brand-soft p-3 text-sm">Plan {wanted} is not one of the newest plans. Another one is shown.</p>
                )}
                <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                  {plans.map((p) => (
                    <Card key={p.id} plan={p} chosen={p === chosen} onChoose={() => setParams({ plan: String(p.id) }, { replace: true })} />
                  ))}
                </ul>
                <Detail plan={chosen} approved={plans.find((p) => p.status === "approved")} onDone={setNotice} />
              </>
            );
          }}
        </Loaded>
      </div>
    </div>
  );
}
