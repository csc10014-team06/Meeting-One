import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "react-router-dom";
import { router } from "./app/router";
import { ToastProvider } from "./ui";
import { PlayerProvider } from "./player/PlayerProvider";
import "./styles/index.css";
import "./styles/v3.css";
import "./styles/redesign.css";

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } },
});

async function start() {
  // VITE_MOCK=1 npm run dev: every screen works without the backend (MSW + data/samples)
  if (import.meta.env.VITE_MOCK === "1") {
    const { worker } = await import("./mocks/browser");
    await worker.start({ onUnhandledRequest: "bypass" });
  }
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <PlayerProvider>
            <RouterProvider router={router} />
          </PlayerProvider>
        </ToastProvider>
      </QueryClientProvider>
    </React.StrictMode>,
  );
}

start();
