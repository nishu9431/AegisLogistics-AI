/** Every page once: the menu, the addresses and the access rules all use this list. */
import type { Role } from "./api/client";

export type Page = {
  path: string;
  title: string;
  about: string;
  step?: number; // the Phase 10 step that builds it; left out once the page exists
  roles?: Role[]; // empty = everyone who is logged in
};

export const PAGES: Page[] = [
  { path: "/", title: "Dashboard", about: "Main numbers: supplies at risk, closed roads and open alerts." },
  { path: "/alerts", title: "Alerts", about: "Warnings and advice, each with its evidence." },
  { path: "/plans", title: "Delivery plans", about: "Compare the three plans and see every truck and load.", step: 4 },
  { path: "/map", title: "Map", about: "Sites, roads and planned trips on the invented map.", step: 4 },
  { path: "/inventory", title: "Inventory", about: "Stock, days of supply and reorder amounts.", step: 5 },
  { path: "/forecasts", title: "Forecasting", about: "Expected demand for the next 30 days, with its range.", step: 5 },
  { path: "/weather", title: "Weather", about: "Weather forecast and the chance that a road closes.", step: 6 },
  { path: "/models", title: "Model performance", about: "Measured test results of every model.", step: 6 },
  { path: "/users", title: "Users", about: "Add accounts and change roles.", step: 6, roles: ["admin"] },
];

export const mayOpen = (page: Page, role: Role) => !page.roles || page.roles.includes(role);

/** What each role can do. The server enforces this; the page only explains it. */
export const ROLE_TEXT: Record<Role, string> = {
  viewer: "You can read everything, but not make decisions.",
  planner: "You can approve or reject plans and advice, and calculate new plans.",
  admin: "You can manage users and retrain the model. Plans are approved by planners.",
};
