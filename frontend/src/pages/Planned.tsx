import { useSession } from "../auth/session";
import { ROLE_TEXT, type Page } from "../pages";

/** Stands in for a page that is not built yet. It shows no numbers, because there are none to show. */
export function Planned({ page }: { page: Page }) {
  const { user } = useSession();
  return (
    <>
      <h1 className="text-2xl font-semibold">{page.title}</h1>
      <p className="mt-1 text-muted">{page.about}</p>
      <div className="mt-6 max-w-xl rounded-lg border border-dashed border-line bg-card p-5">
        <p className="font-medium">This page is not built yet. It comes in step {page.step}.</p>
        {user && <p className="mt-2 text-sm text-muted">You are logged in as {user.role}. {ROLE_TEXT[user.role]}</p>}
      </div>
    </>
  );
}
