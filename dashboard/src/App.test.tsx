/**
 * @vitest-environment jsdom
 */
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import * as useSSEHook from "./hooks/useSSE";

vi.mock("./hooks/useSSE", () => ({
  useSSE: vi.fn(),
}));

const memoryStore: Record<string, string> = {};
vi.stubGlobal("localStorage", {
  getItem: (key: string) => memoryStore[key] ?? null,
  setItem: (key: string, value: string) => {
    memoryStore[key] = value;
  },
  removeItem: (key: string) => {
    delete memoryStore[key];
  },
  clear: () => {
    for (const key of Object.keys(memoryStore)) delete memoryStore[key];
  },
  key: (index: number) => Object.keys(memoryStore)[index] ?? null,
  get length() {
    return Object.keys(memoryStore).length;
  },
});

describe("App", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders disconnected error panel when serverStatus is disconnected", () => {
    vi.mocked(useSSEHook.useSSE).mockReturnValue({
      status: "disconnected",
      reconnect: vi.fn(),
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("Service Unavailable", { status: 503, statusText: "Service Unavailable" })),
    );

    render(<App />);

    expect(screen.getByText("Disconnected")).toBeDefined();
    expect(screen.getByText(/Dashboard can't reach the server/i)).toBeDefined();
    expect(screen.getByText("Retry Connection")).toBeDefined();
  });

  it("eliminates demo mode fallbacks and renders explicit degraded banner on 503/401", async () => {
    vi.mocked(useSSEHook.useSSE).mockReturnValue({
      status: "connected",
      reconnect: vi.fn(),
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/sessions")) {
          return new Response("Unauthorized", { status: 401, statusText: "Unauthorized" });
        }
        return new Response("Service Unavailable", { status: 503, statusText: "Service Unavailable" });
      }),
    );

    render(<App />);

    expect(screen.queryByText(/Private Operator Terminal/i)).toBeNull();
    expect(screen.queryByLabelText("Demo")).toBeNull();

    await waitFor(() => {
      expect(screen.getByTestId("degraded-state-banner")).toBeDefined();
    });
    expect(screen.getAllByText(/HTTP 503 Service Unavailable/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/HTTP 401 Unauthorized/i).length).toBeGreaterThan(0);
  });
});
