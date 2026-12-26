import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

// Leaflet draws with SVG only if this exists, and the test browser (jsdom) does not have it.
Object.defineProperty(SVGSVGElement.prototype, "createSVGRect", { value: () => ({}) });

// jsdom has no layout, so nothing ever changes size.
beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} }));
