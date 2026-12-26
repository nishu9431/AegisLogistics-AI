/** Data that pages read. The same key is loaded once and shared between components. */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, ask } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Advice = Schemas["Advice"];
export type Stock = Schemas["Stock"];
export type Plan = Schemas["Plan"];
export type PlanDetail = Schemas["PlanDetail"];
export type Job = Schemas["Job"];
export type MapLayers = Schemas["MapLayers"];
export type Forecast = Schemas["Forecast"];
export type Status = Advice["status"];

export const useMeta = () =>
  useQuery({ queryKey: ["meta"], queryFn: () => ask(api.GET("/api/meta")), staleTime: 5 * 60_000 });

export const useSummary = () => useQuery({ queryKey: ["summary"], queryFn: () => ask(api.GET("/api/summary")) });

export const useInventory = () => useQuery({ queryKey: ["inventory"], queryFn: () => ask(api.GET("/api/inventory")) });

export const useAdvice = (status: Status) =>
  useQuery({
    queryKey: ["advice", status],
    queryFn: () => ask(api.GET("/api/recommendations", { params: { query: { status } } })),
  });

/** All plans of the newest day. There can be more than three: decided plans are kept when new ones are calculated. */
export const usePlans = () => useQuery({ queryKey: ["plans"], queryFn: () => ask(api.GET("/api/plans")) });

export const usePlan = (id: number) =>
  useQuery({ queryKey: ["plan", id], queryFn: () => ask(api.GET("/api/plans/{plan_id}", { params: { path: { plan_id: id } } })) });

/** `planId`: undefined = still finding out which plan, null = there is no plan. */
export const useMap = (planId: number | null | undefined) =>
  useQuery({
    queryKey: ["map", planId],
    // openapi-fetch turns "exactly two numbers" into "a list of numbers"; the server guarantees two.
    queryFn: async () => (await ask(api.GET("/api/map", { params: { query: planId ? { plan_id: planId } : {} } }))) as MapLayers,
    enabled: planId !== undefined,
    placeholderData: keepPreviousData, // keep drawing the old plan until the new one has arrived
  });

/** The newest calculation, or null. While it runs, ask again every 2 seconds. */
export const useJob = () =>
  useQuery({
    queryKey: ["job"],
    queryFn: () => ask(api.GET("/api/jobs/latest")),
    refetchInterval: (query) => (query.state.data?.status === "running" ? 2000 : false),
  });

export const useForecast = (site: string, category: string, historyDays: number) =>
  useQuery({
    queryKey: ["forecast", site, category, historyDays],
    queryFn: () => ask(api.GET("/api/forecasts/{site}/{category}", { params: { path: { site, category }, query: { history_days: historyDays } } })),
    placeholderData: keepPreviousData,
  });

export const STRATEGY: Record<Plan["strategy"], string> = { lowest_cost: "Lowest cost", balanced: "Balanced", lowest_risk: "Lowest risk" };

/** The plan to show first: the approved one, else the newest balanced one. */
export const firstPlan = (plans: Plan[]): Plan | undefined =>
  plans.find((p) => p.status === "approved") ??
  plans.filter((p) => p.strategy === "balanced" && p.status === "proposed").sort((a, b) => b.id - a.id)[0] ??
  plans.find((p) => p.status === "proposed") ??
  plans[0];
