import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowRightLeft, Bell, Compass, ChevronDown, Menu, ShieldAlert, UserRoundCog } from "lucide-react";
import { identityApi } from "@/api/endpoints";
import { navItemForPath } from "@/app/navigation";
import { EXPLORE_SEEN_KEY, ExploreGuide } from "@/features/explore/ExploreGuide";
import ex from "@/features/explore/explore.module.css";
import { usePendingActions } from "@/app/usePendingActions";
import { useIdentity } from "@/auth/IdentityProvider";
import { ROLE_LABELS, ROLE_ORDER } from "@/auth/permissions";
import { Badge, Button } from "@/components/ui";
import { cx } from "@/lib/cx";
import { ENVIRONMENT, IS_WALKTHROUGH } from "@/lib/environment";
import { initials, personName } from "@/lib/format";
import s from "./layout.module.css";

export function Header({ onOpenMenu }: { onOpenMenu: () => void }) {
  const { user, signOut, signIn } = useIdentity();
  const location = useLocation();
  const navigate = useNavigate();
  const pending = usePendingActions();
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const [switching, setSwitching] = useState<string | null>(null);
  const [exploring, setExploring] = useState(false);
  const [seen, setSeen] = useState(() => localStorage.getItem(EXPLORE_SEEN_KEY) === "1");
  const openExplore = () => { setExploring(true); if (!seen) { localStorage.setItem(EXPLORE_SEEN_KEY, "1"); setSeen(true); } };
  const directory = useQuery({ queryKey: ["identities"], queryFn: ({ signal }) => identityApi.identities(signal), retry: false, staleTime: 300_000, enabled: open });
  const page = location.pathname.startsWith("/cases/") && location.pathname !== "/cases/new"
    ? { label: "Case" } : navItemForPath(location.pathname);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !menuRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", close); };
  }, [open]);

  if (!user) return null;
  const switchAccount = () => { setOpen(false); signOut(); navigate("/identify"); };
  const others = ROLE_ORDER.flatMap((r) => (directory.data?.identities ?? []).filter((i) => i.role === r && i.user_id !== user.user_id));
  /** One-click role change: the backend verifies the account (GET /me) exactly as on the entry page. */
  const switchTo = async (id: string) => {
    setSwitching(id);
    try { await signIn(id); setOpen(false); navigate("/"); }
    catch { setOpen(false); signOut("That account could not be verified. Choose another."); navigate("/identify"); }
    finally { setSwitching(null); }
  };
  return (
    <header className={cx(s.header, "nx-no-print")}>
      <Button variant="ghost" iconOnly icon={<Menu size={18} />} aria-label="Open navigation" className={s.menuButton}
              onClick={onOpenMenu} />
      <div className={s.headerContext}>
        <span className={s.headerProduct}>Disruption Response &amp; Decision Platform</span>
        {page && <span className={s.headerDivider} aria-hidden="true" />}
        {page && <span className={s.headerPage}>{page.label}</span>}
      </div>
      <div className={s.headerActions}>
        <button type="button" className={ex.launch} onClick={openExplore} aria-label="Explore NEXUS: a guide to its capabilities">
          <Compass size={15} aria-hidden="true" /><span className={ex.launchLabel}>Explore</span>{!seen && <span className={ex.newDot} aria-hidden="true" />}
        </button>
        {pending.enabled && pending.ready && (
          <Link to="/approvals" className={cx(s.pending, pending.total > 0 && s.pendingActive)}
                aria-label={`${pending.total} cases need your attention`}>
            <Bell size={16} aria-hidden="true" />
            {pending.total > 0
              ? <span><span className={s.pendingCount}>{pending.total}</span><span className={s.pendingLabel}> need attention</span></span>
              : <span className={s.pendingLabel}>No pending actions</span>}
          </Link>
        )}
        <Badge tone={IS_WALKTHROUGH ? "accent" : "outline"} title={ENVIRONMENT.title}>{ENVIRONMENT.label}</Badge>
        <div className={s.userMenuWrap} ref={menuRef}>
          <button type="button" className={cx(s.userButton, open && s.userButtonOpen)} aria-haspopup="menu"
                  aria-expanded={open} onClick={() => setOpen((v) => !v)}
                  title={`${personName(user.display_name)} · ${ROLE_LABELS[user.role]}`}>
            <span className={s.avatar} aria-hidden="true">{initials(user.display_name)}</span>
            <span className={s.userText}>
              <span className={s.userName}>{personName(user.display_name)}</span>
              <span className={s.userRole}>{ROLE_LABELS[user.role]}</span>
            </span>
            <ChevronDown size={14} aria-hidden="true" />
          </button>
          {open && (
            <div className={s.userMenu} role="menu">
              <div className={s.userMenuSection}>
                <div className={s.userMenuLabel}>Signed in as</div>
                <div className={s.userName} style={{ marginTop: 4 }}>{personName(user.display_name)}</div>
                <div className={s.userRole}>{ROLE_LABELS[user.role]} · <span className="nx-mono">{user.user_id}</span></div>
                <p className={s.userMenuNote}>
                  <ShieldAlert size={12} aria-hidden="true" /> Account selection identifies you to the backend; it is not
                  authentication. The backend checks this account's permissions on every request.
                </p>
              </div>
              {others.length > 0 && (
                <div className={s.userMenuSection}>
                  <div className={s.userMenuLabel}>Switch role</div>
                  {others.map((o) => (
                    <button key={o.user_id} type="button" role="menuitem" className={s.menuItem} disabled={!!switching} onClick={() => void switchTo(o.user_id)}>
                      <ArrowRightLeft size={14} aria-hidden="true" /> {switching === o.user_id ? "Switching…" : ROLE_LABELS[o.role]}
                    </button>
                  ))}
                </div>
              )}
              <div className={s.userMenuSection}>
                <button type="button" role="menuitem" className={s.menuItem} onClick={switchAccount}>
                  <UserRoundCog size={16} aria-hidden="true" /> All accounts
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
      <ExploreGuide open={exploring} onClose={() => setExploring(false)} user={user} />
    </header>
  );
}
