import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { App, newCache } from "./App";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* Without transitions an address change counts at once; otherwise two quick filter changes lose the first one. */}
    <BrowserRouter useTransitions={false}>
      <App cache={newCache()} />
    </BrowserRouter>
  </StrictMode>,
);
