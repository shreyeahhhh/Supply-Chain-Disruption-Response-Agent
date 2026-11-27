/**
 * Role -> capability map. It mirrors the backend role matrix (backend/docs/api.md, "Identity and roles") so the
 * UI can hide what a role cannot use. It is a usability aid only: the backend enforces every permission on
 * every request, and a 403 from the backend always wins.
 */
import type { Role } from "@/api/types";

export type Capability =
  | "cases:read"
  | "cases:submit"
  | "decisions:make"
  | "reviews:act"
  | "reviews:consult"
  | "knowledge:read"
  | "knowledge:ask"
  | "activity:read"
  | "system:read"
  | "knowledge:drafts"
  | "knowledge:approve"
  | "admin:manage"
  | "admin:history";

const ALL: Role[] = ["business_user", "supply_chain_manager", "domain_expert", "administrator", "compliance_reviewer"];

export const CAPABILITY_ROLES: Record<Capability, readonly Role[]> = {
  "cases:read": ALL, //                                   GET /runs, /runs/{id}, /history, /report
  "cases:submit": ["business_user", "supply_chain_manager"], // POST /cases
  "decisions:make": ["supply_chain_manager"], //               POST /runs/{id}/decision
  "reviews:act": ["supply_chain_manager"], //                  POST /runs/{id}/manual-review
  "reviews:consult": ["supply_chain_manager"], //              POST /runs/{id}/manual-review/consultations
  "knowledge:read": ALL, //                                    GET /knowledge/sources
  "knowledge:ask": ALL, //                                     POST /knowledge/ask
  "activity:read": ALL, //                                     GET /runs/{id}/history
  "system:read": ["administrator"], //                         GET /ready
  "knowledge:drafts": ["domain_expert", "administrator", "compliance_reviewer"], // GET /knowledge/drafts
  "knowledge:approve": ["domain_expert"], //                   POST /knowledge/drafts/{doc}/{v}/approve|reject, retire
  "admin:manage": ["administrator"], //                        /admin/users, /admin/settings
  "admin:history": ["administrator", "compliance_reviewer"], // GET /admin/events
};

export function can(role: Role | null | undefined, capability: Capability): boolean {
  return !!role && CAPABILITY_ROLES[capability].includes(role);
}

export const ROLE_LABELS: Record<Role, string> = {
  business_user: "Business User",
  supply_chain_manager: "Supply-Chain Manager",
  domain_expert: "Domain Expert",
  administrator: "Administrator",
  compliance_reviewer: "Compliance Reviewer",
};

export const ROLE_SUMMARIES: Record<Role, string> = {
  business_user: "Submits disruption signals, follows workflow progress, reads reports and asks the documents.",
  supply_chain_manager: "Reviews scenarios and evidence; approves, rejects or requests changes; resolves manual reviews.",
  domain_expert: "Read-only access to cases and evidence; consulted by managers during manual review.",
  administrator: "Read-only access plus system readiness and non-secret configuration.",
  compliance_reviewer: "Read-only access to cases, decisions, evidence and reports for audit.",
};

export const ROLE_ORDER: Role[] = ["supply_chain_manager", "business_user", "domain_expert", "compliance_reviewer",
  "administrator"];
