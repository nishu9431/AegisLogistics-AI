/** The frame around every page: menu, account, and the notice about synthetic data. */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { NavLink, Outlet } from "react-router";
import { api, ask, type Account } from "../api/client";
import { useSession } from "../auth/session";
import { PAGES, mayOpen } from "../pages";

const day = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });

export function Layout({ user }: { user: Account }) {
  const { logout } = useSession();
  const [open, setOpen] = useState(false); // the menu on small screens
  const meta = useQuery({ queryKey: ["meta"], queryFn: () => ask(api.GET("/api/meta")), staleTime: 5 * 60_000 });

  return (
    <div className="min-h-screen md:grid md:grid-cols-[15rem_1fr]">
      <header className="flex flex-col border-line bg-card max-md:border-b md:sticky md:top-0 md:h-screen md:border-r">
        <div className="flex items-center justify-between px-4 py-4">
          <span className="font-semibold">AegisLogistics-AI</span>
          <button
            type="button"
            className="rounded-md border border-line px-3 py-1 text-sm md:hidden"
            aria-expanded={open}
            aria-controls="menu"
            onClick={() => setOpen(!open)}
          >
            Menu
          </button>
        </div>
        <div id="menu" className={`flex-1 flex-col overflow-y-auto md:flex ${open ? "flex" : "hidden"}`}>
          <nav aria-label="Pages" className="flex-1 space-y-1 px-2">
            {PAGES.filter((page) => mayOpen(page, user.role)).map((page) => (
              <NavLink
                key={page.path}
                to={page.path}
                end={page.path === "/"}
                onClick={() => setOpen(false)}
                className={({ isActive }) =>
                  `block rounded-md px-3 py-2 text-sm ${isActive ? "bg-brand-soft font-semibold text-brand-dark" : "hover:bg-page"}`
                }
              >
                {page.title}
              </NavLink>
            ))}
          </nav>
          <div className="border-t border-line p-4 text-sm">
            <p className="truncate" title={user.email}>{user.email}</p>
            <p className="text-muted capitalize">{user.role}</p>
            <button type="button" onClick={logout} className="mt-2 font-medium text-brand hover:underline">
              Log out
            </button>
          </div>
        </div>
      </header>
      <div className="min-w-0">
        <p className="border-b border-line bg-brand-soft px-4 py-2 text-sm md:px-8">
          {meta.data?.notice ?? "Fictional network with synthetic data. Not Indian Army data."}
          {meta.data?.as_of && <> Data up to {day.format(new Date(meta.data.as_of))}.</>}
          {meta.error && <span className="text-danger"> {meta.error.message}</span>}
        </p>
        <main className="p-4 md:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
