/** Data that pages read. The same key is loaded once and shared between components. */
import { useQuery } from "@tanstack/react-query";
import { api, ask } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Advice = Schemas["Advice"];
export type Stock = Schemas["Stock"];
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
