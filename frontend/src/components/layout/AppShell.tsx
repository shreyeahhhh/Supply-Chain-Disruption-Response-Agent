import { useEffect, useState, type ReactNode } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { Header } from "./Header";
import { Sidebar } from "./Sidebar";
import { cx } from "@/lib/cx";
import s from "./layout.module.css";

const COLLAPSE_KEY = "nexus.sidebar.collapsed";

export function AppShell({ children }: { children?: ReactNode }) {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === "1");
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setMobileOpen(false), [location.pathname]);
  useEffect(() => localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0"), [collapsed]);
  return (
    <div className={cx(s.shell, collapsed && s.shellCollapsed)}>
      <a href="#main" className={s.skip}>Skip to content</a>
      <Sidebar collapsed={collapsed} onToggleCollapsed={() => setCollapsed((v) => !v)} mobileOpen={mobileOpen}
               onNavigate={() => setMobileOpen(false)} />
      {mobileOpen && <div className={s.scrim} onClick={() => setMobileOpen(false)} aria-hidden="true" />}
      <div className={s.main}>
        <Header onOpenMenu={() => setMobileOpen(true)} />
        <main id="main" className={s.content} tabIndex={-1}>
          <div key={location.pathname} className={s.pageIn}>{children ?? <Outlet />}</div>
        </main>
      </div>
    </div>
  );
}
