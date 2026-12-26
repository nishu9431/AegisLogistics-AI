import type { ReactNode } from "react";

/** A short message in the middle of the page: loading, an error, or no access. */
export function Message({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mx-auto mt-16 max-w-md px-4 text-center" role="status">
      <h1 className="text-lg font-semibold">{title}</h1>
      {children && <div className="mt-2 text-muted">{children}</div>}
    </div>
  );
}

export const buttonStyle =
  "rounded-md bg-brand px-4 py-2 font-medium text-white hover:bg-brand-dark disabled:cursor-not-allowed disabled:opacity-60";

export const lightButton =
  "rounded-md border border-line bg-card px-3 py-1.5 text-sm font-medium hover:bg-page disabled:opacity-60";
