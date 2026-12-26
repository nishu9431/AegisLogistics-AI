import { useSearchParams } from "react-router";

/** Filters kept in the address, so they can be linked and survive a reload. */
export function useFilters() {
  const [params, setParams] = useSearchParams();
  return {
    get: (name: string) => params.get(name) ?? "",
    change(name: string, value: string) {
      const next = new URLSearchParams(params);
      if (value) next.set(name, value);
      else next.delete(name);
      setParams(next, { replace: true });
    },
    clear: () => setParams({}, { replace: true }),
  };
}
