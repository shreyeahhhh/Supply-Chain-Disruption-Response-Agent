/**
 * The NEXUS response flow as a diagram: the workflow stages the backend actually runs, the four deterministic checks
 * and the human decision. Illustrative structure only; it shows no case data.
 */
import { ClipboardCheck, FileSearch, GitBranch, Radio, ShieldCheck, Truck, UserCheck, type LucideIcon } from "lucide-react";
import s from "./landing.module.css";

const NODES: Array<{ label: string; icon: LucideIcon }> = [
  { label: "Signal", icon: Radio },
  { label: "Context", icon: Truck },
  { label: "Evidence", icon: FileSearch },
  { label: "Scenarios", icon: GitBranch },
  { label: "Validation", icon: ShieldCheck },
  { label: "Decision", icon: UserCheck },
];

const CHECKS = ["Stock available", "Arrives by the required date", "Within approved spend", "Approved supplier"];
const DOCS = ["Supplier contracts", "Disruption procedures", "Supplier policies"];

export function ProcessDiagram() {
  const x = (i: number) => 52 + i * 99;
  return (
    <svg className={s.diagram} viewBox="0 0 600 300" role="img"
         aria-label="How NEXUS handles a disruption: signal, supplier context, approved evidence, response scenarios, four deterministic checks, and a manager's decision.">
      {/* faint grid */}
      <defs>
        <pattern id="nx-grid" width="20" height="20" patternUnits="userSpaceOnUse">
          <path d="M20 0H0V20" fill="none" stroke="rgba(255,255,255,0.05)" strokeWidth="1" />
        </pattern>
      </defs>
      <rect width="600" height="300" fill="url(#nx-grid)" rx="10" />

      {/* connector */}
      <path id="nx-flow" d={`M${x(0)} 70 H${x(5)}`} stroke="rgba(255,255,255,0.22)" strokeWidth="2" fill="none" />
      <path d={`M${x(0)} 70 H${x(5)}`} className={s.flowLine} strokeWidth="2" fill="none" />
      <circle r="4" className={s.flowDot}>
        <animateMotion dur="6s" repeatCount="indefinite" path={`M${x(0)} 70 H${x(5)}`} />
      </circle>

      {NODES.map((n, i) => {
        const Icon = n.icon;
        const last = i === NODES.length - 1;
        return (
          <g key={n.label} className={s.node} style={{ animationDelay: `${i * 90}ms` }}>
            <circle cx={x(i)} cy={70} r={24} className={last ? s.nodeDecision : s.nodeCircle} />
            <Icon x={x(i) - 10} y={60} width={20} height={20} color="#fff" strokeWidth={1.8} aria-hidden="true" />
            <text x={x(i)} y={116} textAnchor="middle" className={s.nodeLabel}>{n.label}</text>
          </g>
        );
      })}

      {/* evidence detail */}
      <g className={s.panelIn} style={{ animationDelay: "500ms" }}>
        <line x1={x(2)} y1={128} x2={x(2)} y2={156} className={s.tick} />
        <rect x={20} y={156} width={250} height={122} rx={8} className={s.panel} />
        <text x={36} y={180} className={s.panelTitle}>Approved documents only</text>
        {DOCS.map((d, i) => (
          <g key={d}>
            <rect x={36} y={194 + i * 25} width={16} height={18} rx={2} className={s.docIcon} />
            <line x1={40} y1={200 + i * 25} x2={48} y2={200 + i * 25} className={s.docLine} />
            <line x1={40} y1={205 + i * 25} x2={48} y2={205 + i * 25} className={s.docLine} />
            <text x={62} y={207 + i * 25} className={s.panelText}>{d}</text>
          </g>
        ))}
      </g>

      {/* checks detail */}
      <g className={s.panelIn} style={{ animationDelay: "650ms" }}>
        <line x1={x(4)} y1={128} x2={x(4)} y2={156} className={s.tick} />
        <rect x={290} y={156} width={200} height={122} rx={8} className={s.panel} />
        <text x={306} y={180} className={s.panelTitle}>Four deterministic checks</text>
        {CHECKS.map((c, i) => (
          <g key={c}>
            <circle cx={313} cy={202 + i * 21} r={6} className={s.checkDot} />
            <path d={`M310 ${202 + i * 21} l2 2 l4 -4`} className={s.checkMark} />
            <text x={326} y={206 + i * 21} className={s.panelText}>{c}</text>
          </g>
        ))}
      </g>

      {/* human decision */}
      <g className={s.panelIn} style={{ animationDelay: "800ms" }}>
        <line x1={x(5)} y1={128} x2={x(5)} y2={156} className={s.tick} />
        <rect x={505} y={156} width={80} height={122} rx={8} className={s.panelDecision} />
        <ClipboardCheck x={533} y={172} width={24} height={24} color="#9fe2c4" strokeWidth={1.8} aria-hidden="true" />
        <text x={545} y={218} textAnchor="middle" className={s.panelTitle}>Manager</text>
        <text x={545} y={236} textAnchor="middle" className={s.panelText}>approves,</text>
        <text x={545} y={251} textAnchor="middle" className={s.panelText}>rejects or</text>
        <text x={545} y={266} textAnchor="middle" className={s.panelText}>reviews</text>
      </g>
    </svg>
  );
}
