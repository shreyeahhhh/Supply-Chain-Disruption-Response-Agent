/**
 * "Explore NEXUS": an optional, dismissible guide to the product's real capabilities. Each step links to the page
 * where that capability lives, using cases returned by GET /runs; when no suitable case exists yet the step says
 * so instead of linking anywhere. It never changes data and never opens on its own.
 */
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  ArrowRight, ClipboardCheck, FilePlus2, FileSearch, FileText, GitBranch, History, RefreshCcw, ShieldCheck, Truck, type LucideIcon,
} from "lucide-react";
import { runsApi } from "@/api/endpoints";
import type { Me, RunSummary } from "@/api/types";
import { can } from "@/auth/permissions";
import { Drawer } from "@/components/ui";
import { urgencyOrder } from "@/features/overview/derive";
import s from "./explore.module.css";

export const EXPLORE_SEEN_KEY = "nexus.explore.seen";

interface Step { icon: LucideIcon; title: string; text: string; to: string | null; who?: string; unavailable?: string }

export function exploreSteps(runs: RunSummary[], user: Me): Step[] {
  const awaiting = runs.filter((r) => r.status === "awaiting_approval").sort(urgencyOrder)[0];
  const review = runs.filter((r) => r.status === "manual_review").sort(urgencyOrder)[0];
  const completed = runs.filter((r) => r.status === "completed").sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];
  const sample = awaiting ?? review ?? completed ?? runs.find((r) => r.case_id);
  const at = (r: RunSummary | undefined, tab: string) => (r ? `/cases/${r.run_id}?tab=${tab}` : null);
  const canSubmit = can(user.role, "cases:submit");
  const canDecide = can(user.role, "decisions:make");
  return [
    { icon: FilePlus2, title: "Report a disruption", text: "Supplier, item, quantity, required date and spend limit, in four short steps.",
      to: canSubmit ? "/cases/new" : null, who: canSubmit ? undefined : "Business User or Supply-Chain Manager",
      unavailable: canSubmit ? undefined : "Switch to a Business User or Supply-Chain Manager to report one." },
    { icon: Truck, title: "Supplier and stock context", text: "Capacity, stock on hand and logistics options gathered for the case.", to: at(sample, "summary") },
    { icon: FileSearch, title: "Approved evidence", text: "The contract, procedure and policy passages retrieved for the case.", to: at(sample, "documents") },
    { icon: GitBranch, title: "Response scenarios", text: "Alternative plans with cost, delivery date and risk, side by side.", to: at(sample, "plans") },
    { icon: ShieldCheck, title: "Deterministic checks", text: "Stock, required date, spend limit and approved supplier; see why a plan fails.", to: at(review ?? sample, "plans") },
    { icon: ClipboardCheck, title: "Manager decision", text: "Approve one eligible plan, reject them, or request new plans, with a recorded reason.",
      to: at(awaiting, "decision"), who: canDecide ? undefined : "Supply-Chain Manager",
      unavailable: awaiting ? undefined : "No case is waiting for approval right now." },
    { icon: RefreshCcw, title: "Further review", text: "When evidence or feasibility falls short, a manager closes, escalates or retries.",
      to: at(review, "decision"), unavailable: review ? undefined : "No case is in further review right now." },
    { icon: FileText, title: "Final report", text: "The approved plan with its supporting evidence and decision record.",
      to: at(completed, "report"), unavailable: completed ? undefined : "Appears once a manager approves a plan." },
    { icon: History, title: "Audit trail", text: "Every workflow event and decision, grouped by day and case.", to: "/activity" },
  ];
}

export function ExploreGuide({ open, onClose, user }: { open: boolean; onClose: () => void; user: Me }) {
  const runs = useQuery({ queryKey: ["runs", "all"], queryFn: ({ signal }) => runsApi.list({ limit: 200 }, signal), enabled: open });
  const steps = exploreSteps(runs.data ?? [], user);
  return (
    <Drawer open={open} title="Explore NEXUS" subtitle="The path a disruption takes, with links to each step" onClose={onClose} width={440}>
      <ol className={s.steps}>
        {steps.map((st, i) => {
          const Icon = st.icon;
          const body = (
            <>
              <span className={s.index} aria-hidden="true"><Icon size={16} /></span>
              <span className={s.main}>
                <span className={s.title}><span className={s.no}>{i + 1}</span>{st.title}</span>
                <span className={s.text}>{st.text}</span>
                {st.who && st.to && <span className={s.who}>Performed by a {st.who}; you can view it.</span>}
                {!st.to && st.unavailable && <span className={s.who}>{st.unavailable}</span>}
              </span>
              {st.to && <ArrowRight size={15} className={s.go} aria-hidden="true" />}
            </>
          );
          return (
            <li key={st.title}>
              {st.to ? <Link to={st.to} className={s.step} onClick={onClose}>{body}</Link> : <div className={`${s.step} ${s.stepOff}`}>{body}</div>}
            </li>
          );
        })}
      </ol>
      <p className={s.foot}>Links open real cases from this environment. Switch roles from your account menu to see each workspace.</p>
    </Drawer>
  );
}
