import { NavLink } from "react-router-dom";
import { ChevronsLeft, ChevronsRight } from "lucide-react";
import { NAV_ITEMS, NAV_SECTIONS } from "@/app/navigation";
import { usePendingActions } from "@/app/usePendingActions";
import { useIdentity } from "@/auth/IdentityProvider";
import { can } from "@/auth/permissions";
import { cx } from "@/lib/cx";
import { Wordmark } from "./Logo";
import s from "./layout.module.css";

export function Sidebar({ collapsed, onToggleCollapsed, mobileOpen, onNavigate }: {
  collapsed: boolean;
  onToggleCollapsed: () => void;
  mobileOpen: boolean;
  onNavigate: () => void;
}) {
  const { user } = useIdentity();
  const pending = usePendingActions();
  const items = NAV_ITEMS.filter((item) => can(user?.role, item.capability));
  return (
    <aside className={cx(s.sidebar, collapsed && s.collapsed, mobileOpen && s.sidebarOpen, "nx-no-print")} aria-label="Primary">
      <div className={s.brand}>
        <NavLink to="/" aria-label="NEXUS overview" onClick={onNavigate}>
          <Wordmark inverse compact={collapsed} />
        </NavLink>
      </div>
      <nav className={s.nav}>
        {NAV_SECTIONS.map((section) => {
          const sectionItems = items.filter((i) => i.section === section);
          if (sectionItems.length === 0) return null;
          return (
            <div key={section} className={s.section}>
              <div className={s.sectionLabel}>{section}</div>
              {sectionItems.map((item) => (
                <NavLink
                  key={item.key}
                  to={item.path}
                  end={item.path === "/" || item.path === "/cases"}
                  className={({ isActive }) => cx(s.navLink, isActive && s.navLinkActive)}
                  title={collapsed ? item.label : undefined}
                  onClick={onNavigate}
                >
                  <item.icon size={18} className={s.navIcon} aria-hidden="true" />
                  <span className={s.navText}>{item.label}</span>
                  {item.key === "approvals" && pending.ready && pending.total > 0 && (
                    <span className={s.navCount} aria-label={`${pending.total} pending`}>{pending.total}</span>
                  )}
                </NavLink>
              ))}
            </div>
          );
        })}
      </nav>
      <div className={s.sidebarFooter}>
        <span className={s.footerText}>Synthetic environment · identification only, not authentication</span>
        <button type="button" className={s.collapseButton} onClick={onToggleCollapsed}
                aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}>
          {collapsed ? <ChevronsRight size={16} aria-hidden="true" /> : <ChevronsLeft size={16} aria-hidden="true" />}
          <span className={s.navText}>Collapse</span>
        </button>
      </div>
    </aside>
  );
}
