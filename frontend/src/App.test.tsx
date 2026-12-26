/** Login, menu and roles, with a pretend server. The real server is tested in ../tests/test_api.py. */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { expect, test, vi } from "vitest";
import { App, newCache } from "./App";
import { getToken, setToken, type Role } from "./api/client";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Each person's token is "token-<role>" and their email is "<role>@example.com". */
function server(special: (path: string, request: Request) => Response | undefined = () => undefined) {
  const calls: { path: string; token: string | null; body: string }[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    const token = request.headers.get("Authorization");
    const body = await request.clone().text();
    calls.push({ path, token, body });
    const answer = special(path, request);
    if (answer) return answer;
    const account = (role: string) => ({ id: 1, email: `${role}@example.com`, role, is_active: true });
    if (path === "/api/auth/login") {
      const form = new URLSearchParams(body);
      if (form.get("password") !== "right & proper+1") return json({ detail: "Wrong email or password." }, 401);
      const role = form.get("username")!.split("@")[0]!;
      return json({ access_token: `token-${role}`, token_type: "bearer", expires_in: 28800, user: account(role) });
    }
    if (!token) return json({ detail: "Not authenticated" }, 401);
    if (path === "/api/auth/me") return json(account(token.replace("Bearer token-", "")));
    if (path === "/api/meta") return json({ notice: "Synthetic test notice.", as_of: "2025-12-31", sites: [], categories: [], sources: [] });
    return json({ detail: "Not Found" }, 404);
  });
  return calls;
}

function open(path = "/", role?: Role) {
  if (role) setToken(`token-${role}`);
  render(<MemoryRouter initialEntries={[path]}><App cache={newCache()} /></MemoryRouter>);
  return userEvent.setup();
}

async function logIn(user: ReturnType<typeof userEvent.setup>, email: string, password = "right & proper+1") {
  await user.type(await screen.findByLabelText("Email"), email);
  await user.type(screen.getByLabelText("Password"), password);
  await user.click(screen.getByRole("button", { name: "Log in" }));
}

const menu = async () =>
  within(await screen.findByRole("navigation", { name: "Pages" })).getAllByRole("link").map((link) => link.textContent);

test("a visitor must log in, then returns to the page they wanted", async () => {
  const calls = server();
  const user = open("/inventory");
  await logIn(user, "planner@example.com");
  expect(await screen.findByRole("heading", { name: "Inventory" })).toBeVisible();
  expect(await screen.findByText(/Synthetic test notice.*31 Dec 2025/)).toBeVisible();
  expect(getToken()).toBe("token-planner");
  expect(calls.find((c) => c.path === "/api/meta")!.token).toBe("Bearer token-planner");
});

test("a wrong password shows the server's message and keeps the person out", async () => {
  server();
  const user = open();
  await logIn(user, "planner@example.com", "wrong");
  expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email or password.");
  expect(screen.getByRole("button", { name: "Log in" })).toBeEnabled();
  expect(getToken()).toBeNull();
});

test.each([
  ["too many attempts", () => json({ detail: "Too many failed logins. Try again in 15 minutes." }, 429), "Too many failed logins"],
  ["the API is off (empty 500 from the proxy)", () => new Response("", { status: 500 }), "Is the API running?"],
  ["no connection", () => { throw new TypeError("Failed to fetch"); }, "Is the API running?"],
])("login problem: %s", async (_name, answer, message) => {
  server((path) => (path === "/api/auth/login" ? answer() : undefined));
  const user = open();
  await logIn(user, "planner@example.com");
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
});

test.each<[Role, boolean]>([["viewer", false], ["planner", false], ["admin", true]])("menu of a %s", async (role, users) => {
  server();
  open("/", role);
  const links = await menu();
  expect(links).toContain("Dashboard");
  expect(links.includes("Users")).toBe(users);
  expect(links).toHaveLength(users ? 9 : 8);
});

test("typing the address of the users page does not help a planner", async () => {
  server();
  open("/users", "planner");
  expect(await screen.findByText("You cannot open this page")).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Users" })).toBeNull();
});

test("after logging out, the next person gets their own role and starts at the dashboard", async () => {
  server();
  const user = open("/users", "admin");
  await screen.findByRole("heading", { name: "Users" });
  await user.click(screen.getByRole("button", { name: "Log out" }));
  expect(getToken()).toBeNull();
  await logIn(user, "viewer@example.com");
  expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeVisible();
  expect(screen.getByText("viewer@example.com")).toBeVisible();
  expect(await menu()).not.toContain("Users");
});

test("an expired login goes back to the login page with an explanation", async () => {
  server((path) => (path === "/api/meta" ? json({ detail: "Please log in again." }, 401) : undefined));
  open("/", "viewer");
  expect(await screen.findByText(/Your session has ended/)).toBeVisible();
  await waitFor(() => expect(getToken()).toBeNull());
});

test("a reload while the API is off keeps the login and offers another try", async () => {
  let off = true;
  server(() => (off ? new Response("", { status: 500 }) : undefined));
  const user = open("/", "planner");
  const again = await screen.findByRole("button", { name: "Try again" }, { timeout: 4000 });
  expect(getToken()).toBe("token-planner");
  off = false;
  await user.click(again);
  expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeVisible();
});

test("an unknown address says so", async () => {
  server();
  open("/nothing-here", "viewer");
  expect(await screen.findByText("Page not found")).toBeVisible();
});
