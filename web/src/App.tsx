import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { Box, FolderCheck, GitPullRequest, Layers } from "lucide-react";
import { BrowserRouter, NavLink, Route, Routes, useLocation } from "react-router-dom";

import { Badge } from "@/components/ui";
import { api } from "@/lib/api";
import { IntakePage } from "@/pages/IntakePage";
import { PackagesPage } from "@/pages/PackagesPage";
import { RfcPage } from "@/pages/RfcPage";
import { StatusPage } from "@/pages/StatusPage";

const queryClient = new QueryClient();

function ShellLayout() {
  const location = useLocation();
  const isQrRoute = location.pathname.startsWith("/status/");
  const healthQ = useQuery({ queryKey: ["health"], queryFn: api.health });

  const navItems = [
    { to: "/", label: "Объект и 3D", icon: Box },
    { to: "/packages", label: "Пакеты и Светофор", icon: FolderCheck },
    { to: "/rfc", label: "Запросы правки (RFC)", icon: GitPullRequest },
  ];

  return (
    <div className="min-h-screen bg-stone-50 text-stone-900">
      {!isQrRoute && (
        <header className="sticky top-0 z-30 border-b border-stone-200 bg-white/95 backdrop-blur">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
            <div className="flex items-center gap-3">
              <div className="flex size-10 items-center justify-center rounded-xl bg-slate-900 text-white">
                <Layers className="size-5" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-base font-bold tracking-tight text-stone-900">
                    Karkas Desk
                  </span>
                  <Badge variant="neutral">MVP v0.1</Badge>
                </div>
                <p className="text-xs text-stone-500">ISO 19650 · Локальный инженерный конвейер</p>
              </div>
            </div>

            <nav className="flex flex-wrap items-center gap-1.5">
              {navItems.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === "/"}
                  className={({ isActive }) =>
                    `inline-flex min-h-[40px] items-center gap-2 rounded-lg px-3.5 text-sm font-medium transition-colors ${
                      isActive
                        ? "bg-slate-900 text-white"
                        : "text-stone-700 hover:bg-stone-100"
                    }`
                  }
                >
                  <Icon className="size-4" />
                  {label}
                </NavLink>
              ))}
            </nav>

            <div className="hidden items-center gap-2 md:flex">
              <Badge variant={healthQ.data?.freecad_available ? "green" : "amber"}>
                FreeCAD {healthQ.data?.freecad_available ? "OK" : "—"}
              </Badge>
              <Badge variant={healthQ.data?.blender_available ? "green" : "amber"}>
                Blender {healthQ.data?.blender_available ? "OK" : "—"}
              </Badge>
            </div>
          </div>
        </header>
      )}

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        <Routes>
          <Route path="/" element={<IntakePage />} />
          <Route path="/packages" element={<PackagesPage />} />
          <Route path="/rfc" element={<RfcPage />} />
          <Route path="/status/:pkg/:version" element={<StatusPage />} />
        </Routes>
      </main>
    </div>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <ShellLayout />
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
