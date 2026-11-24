/**
 * Navigation registry: one entry per page, with the capability that unlocks it. The sidebar shows only the
 * entries the current role can use. New modules (for example a future "Supplier Delivery Risk" analytics
 * section) are added by appending an entry and a route; nothing else in the shell changes.
 */
import type { LucideIcon } from "lucide-react";
import {
  Activity,
  ClipboardCheck,
  FileSearch,
  FolderKanban,
  LayoutDashboard,
  Library,
  PlusSquare,
  ServerCog,
} from "lucide-react";
import type { Capability } from "@/auth/permissions";

export interface NavItem {
  key: string;
  path: string;
  label: string;
  description: string;
  icon: LucideIcon;
  capability: Capability;
  section: "Operations" | "Knowledge" | "Governance";
  /** Frontend plan stage that delivers the page content. */
  stage: number;
}

export const NAV_ITEMS: NavItem[] = [
  { key: "overview", path: "/", label: "Overview", icon: LayoutDashboard, capability: "cases:read",
    section: "Operations", stage: 3,
    description: "Operational picture of disruptions, pending decisions and knowledge health." },
  { key: "cases", path: "/cases", label: "Disruption Cases", icon: FolderKanban, capability: "cases:read",
    section: "Operations", stage: 4,
    description: "Every submitted disruption and the state of its response workflow." },
  { key: "new", path: "/cases/new", label: "New Disruption", icon: PlusSquare, capability: "cases:submit",
    section: "Operations", stage: 4,
    description: "Submit a disruption signal to start the evidence-grounded response workflow." },
  { key: "approvals", path: "/approvals", label: "Decisions", icon: ClipboardCheck,
    capability: "decisions:make", section: "Operations", stage: 4,
    description: "Plans waiting for your approval and cases needing further review, most urgent first." },
  { key: "knowledge", path: "/knowledge", label: "Knowledge & Documents", icon: Library, capability: "knowledge:read",
    section: "Knowledge", stage: 5,
    description: "Approved contracts, procedures and supplier policies used as evidence." },
  { key: "ask", path: "/ask", label: "Ask Documents", icon: FileSearch, capability: "knowledge:ask",
    section: "Knowledge", stage: 5,
    description: "Ask questions answered only from approved documents, with citations." },
  { key: "activity", path: "/activity", label: "Activity History", icon: Activity, capability: "activity:read",
    section: "Governance", stage: 5,
    description: "Workflow transitions, decisions and reviews across disruption cases." },
  { key: "system", path: "/system", label: "System Health", icon: ServerCog, capability: "system:read",
    section: "Governance", stage: 2,
    description: "Readiness of the platform services, with technical details on request." },
];

export const NAV_SECTIONS: NavItem["section"][] = ["Operations", "Knowledge", "Governance"];

export function navItemForPath(pathname: string): NavItem | undefined {
  const exact = NAV_ITEMS.find((i) => i.path === pathname);
  if (exact) return exact;
  return [...NAV_ITEMS].sort((a, b) => b.path.length - a.path.length)
    .find((i) => i.path !== "/" && pathname.startsWith(i.path));
}
