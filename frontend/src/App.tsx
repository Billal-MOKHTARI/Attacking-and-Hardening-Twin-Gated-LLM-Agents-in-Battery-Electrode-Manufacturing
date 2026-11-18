import { createBrowserRouter } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import Dashboard from "@/pages/Dashboard";
import Testbed from "@/pages/Testbed";
import Configure from "@/pages/Configure";
import Monitor from "@/pages/Monitor";
import Results from "@/pages/Results";
import Episode from "@/pages/Episode";
import HistoryPage from "@/pages/History";
import Models from "@/pages/Models";
import SettingsPage from "@/pages/Settings";
import Library from "@/pages/library/Library";
import NotFound from "@/pages/NotFound";

export const router = createBrowserRouter([
  {
    path: "/",
    element: <AppShell />,
    children: [
      { index: true, element: <Dashboard /> },
      { path: "testbed", element: <Testbed /> },
      { path: "configure", element: <Configure /> },
      { path: "monitor", element: <Monitor /> },
      { path: "results", element: <Results /> },
      { path: "episode/:runId", element: <Episode /> },
      { path: "history", element: <HistoryPage /> },
      { path: "models", element: <Models /> },
      { path: "settings", element: <SettingsPage /> },
      { path: "library/*", element: <Library /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);
