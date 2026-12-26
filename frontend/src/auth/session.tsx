/** Who is logged in. Any component can ask with useSession(). */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ask, getToken, onRefused, setToken, type Account } from "../api/client";

type Session = {
  user: Account | null;
  hasToken: boolean;
  problem: Error | null; // the token could not be checked, for example because the API is off
  retry: () => void;
  ended: "expired" | "logout" | null; // how the last session ended
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
};

const Context = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(Context);
  if (!session) throw new Error("useSession needs a SessionProvider around it");
  return session;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const cache = useQueryClient();
  const [hasToken, setHasToken] = useState(() => getToken() !== null);
  const [ended, setEnded] = useState<Session["ended"]>(null);
  // After a reload only the token is left, so ask the server whose it is. The role always comes from the server.
  const me = useQuery({ queryKey: ["me"], queryFn: () => ask(api.GET("/api/auth/me")), enabled: hasToken });

  function end(how: "expired" | "logout") {
    setToken(null);
    cache.clear(); // the next person must not see this person's data
    setHasToken(false);
    setEnded(how);
  }

  useEffect(() => {
    onRefused(() => end("expired"));
    return () => onRefused(() => {});
  });

  async function login(email: string, password: string) {
    const form = { username: email, password, scope: "" };
    const reply = await ask(
      api.POST("/api/auth/login", { body: form, headers: { "Content-Type": "application/x-www-form-urlencoded" } }),
    );
    setToken(reply.access_token);
    cache.setQueryData(["me"], reply.user);
    setEnded(null);
    setHasToken(true);
  }

  const user = hasToken ? (me.data ?? null) : null;
  const value: Session = {
    user, hasToken, ended, login,
    problem: user ? null : me.error,
    retry: () => void me.refetch(),
    logout: () => end("logout"),
  };
  return <Context value={value}>{children}</Context>;
}
