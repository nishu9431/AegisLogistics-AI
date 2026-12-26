import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router";
import { useSession } from "../auth/session";
import { buttonStyle } from "../components/Message";

const input = "mt-1 block w-full rounded-md border border-line bg-card px-3 py-2";

export function Login() {
  const { hasToken, ended, login } = useSession();
  const back = (useLocation().state as { from?: string } | null)?.from ?? "/";
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (hasToken) return <Navigate to={back} replace />;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      await login(String(form.get("email")).trim(), String(form.get("password")));
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-screen place-items-center p-4">
      <title>Log in | AegisLogistics-AI</title>
      <form onSubmit={submit} className="w-full max-w-sm rounded-lg border border-line bg-card p-6">
        <h1 className="text-xl font-semibold">AegisLogistics-AI</h1>
        <p className="mt-1 text-sm text-muted">Shortage prediction and delivery planning for a fictional supply network.</p>
        {ended === "expired" && !error && (
          <p role="status" className="mt-4 rounded-md bg-brand-soft p-3 text-sm">Your session has ended. Please log in again.</p>
        )}
        <label className="mt-5 block text-sm font-medium">
          Email
          <input className={input} name="email" type="email" autoComplete="username" required autoFocus />
        </label>
        <label className="mt-4 block text-sm font-medium">
          Password
          <input className={input} name="password" type="password" autoComplete="current-password" required />
        </label>
        {error && <p role="alert" className="mt-4 rounded-md bg-danger-soft p-3 text-sm text-danger">{error}</p>}
        <button className={`${buttonStyle} mt-5 w-full`} disabled={busy}>{busy ? "Logging in…" : "Log in"}</button>
        <p className="mt-4 text-xs text-muted">All stock, demand and road data is synthetic. It is not Indian Army data.</p>
      </form>
    </main>
  );
}
