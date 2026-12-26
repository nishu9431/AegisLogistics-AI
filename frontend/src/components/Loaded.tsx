import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";

/** Shows "loading", an error with a retry button, or the data. Every page uses this for every request. */
export function Loaded<T>({ query, what, children }: { query: UseQueryResult<T>; what: string; children: (data: T) => ReactNode }) {
  const { data, error, isFetching, refetch } = query;
  return (
    <>
      {error && (
        <div role="alert" className="mb-4 rounded-lg border border-line bg-danger-soft p-4">
          <p className="font-medium text-danger">Could not load {what}</p>
          <p className="mt-1 text-sm">{error.message}{data !== undefined && " The information below may be out of date."}</p>
          <button
            type="button"
            className="mt-3 rounded-md border border-line bg-card px-3 py-1.5 text-sm font-medium hover:bg-page disabled:opacity-60"
            disabled={isFetching}
            onClick={() => void refetch()}
          >
            {isFetching ? "Trying…" : "Try again"}
          </button>
        </div>
      )}
      {data !== undefined ? children(data) : !error && (
        <div role="status" className="rounded-lg border border-line bg-card p-5 text-muted">
          <p>Loading {what}…</p>
          <div className="mt-3 h-3 w-2/3 rounded bg-page motion-safe:animate-pulse" />
          <div className="mt-2 h-3 w-1/2 rounded bg-page motion-safe:animate-pulse" />
        </div>
      )}
    </>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-line bg-card p-6 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="mt-1 text-sm text-muted">{children}</div>}
    </div>
  );
}
