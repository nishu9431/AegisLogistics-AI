import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Suspense, lazy, type ComponentType, type ReactNode } from "react";
import { Link, Navigate, Route, Routes, useLocation } from "react-router";
import { ApiError } from "./api/client";
import { SessionProvider, useSession } from "./auth/session";
import { Layout } from "./components/Layout";
import { Message, buttonStyle } from "./components/Message";
import { PAGES, mayOpen, type Page } from "./pages";
import { Alerts } from "./pages/Alerts";
import { Dashboard } from "./pages/Dashboard";
import { Inventory } from "./pages/Inventory";
import { Login } from "./pages/Login";
import { Planned } from "./pages/Planned";
import { Plans } from "./pages/Plans";

// The map and chart libraries are large, so each is only downloaded when its page is opened.
const Forecasts = lazy(() => import("./pages/Forecasts"));
const MapPage = lazy(() => import("./pages/Map"));

/** Everything except the login page needs a user. */
function Private() {
  const { user, hasToken, problem, retry, ended } = useSession();
  const here = useLocation();
  // Return to this page after logging in again, but not after choosing "Log out": the next person may be someone else.
  if (!hasToken) return <Navigate to="/login" replace state={ended === "logout" ? null : { from: here.pathname + here.search }} />;
  if (user) return <Layout user={user} />;
  if (problem)
    return (
      <Message title="Your login could not be checked">
        <p>{problem.message}</p>
        <button type="button" className={`${buttonStyle} mt-4`} onClick={retry}>Try again</button>
      </Message>
    );
  return <Message title="Loading…" />;
}

function Allowed({ page, children }: { page: Page; children: ReactNode }) {
  const { user } = useSession();
  if (user && !mayOpen(page, user.role))
    return <Message title="You cannot open this page">It is only for: {page.roles?.join(", ")}.</Message>;
  return (
    <>
      <title>{`${page.title} | AegisLogistics-AI`}</title>
      <Suspense fallback={<Message title="Loading…" />}>{children}</Suspense>
    </>
  );
}

/** The pages that exist so far. Every other page in the list shows "not built yet". */
const BUILT: Record<string, ComponentType> = { "/": Dashboard, "/alerts": Alerts, "/plans": Plans, "/map": MapPage, "/inventory": Inventory, "/forecasts": Forecasts };

function Pages() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Private />}>
        {PAGES.map((page) => {
          const Built = BUILT[page.path];
          return (
            <Route
              key={page.path}
              path={page.path}
              element={<Allowed page={page}>{Built ? <Built /> : <Planned page={page} />}</Allowed>}
            />
          );
        })}
        <Route
          path="*"
          element={<Message title="Page not found"><Link to="/" className="text-brand underline">Go to the dashboard</Link></Message>}
        />
      </Route>
    </Routes>
  );
}

export const newCache = () =>
  new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        // Try once more when the server had a problem, never when it refused.
        retry: (failed, error) => failed < 1 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
      },
    },
  });

export function App({ cache }: { cache: QueryClient }) {
  return (
    <QueryClientProvider client={cache}>
      <SessionProvider>
        <Pages />
      </SessionProvider>
    </QueryClientProvider>
  );
}
