/**
 * Which dataset this frontend is connected to, set at start-up with VITE_NEXUS_ENVIRONMENT (no secret involved).
 * "walkthrough" marks the separate, resettable walkthrough dataset; anything else is the official presentation
 * dataset. Shown in the header and on the entry page so the active environment is always clear.
 */
const raw = String(import.meta.env.VITE_NEXUS_ENVIRONMENT ?? "").trim().toLowerCase();

export const IS_WALKTHROUGH = raw === "walkthrough";

export const ENVIRONMENT = IS_WALKTHROUGH
  ? { label: "Walkthrough environment", short: "Walkthrough", title: "Separate, resettable walkthrough dataset. All data is synthetic." }
  : { label: "Synthetic data", short: "Synthetic", title: "All data in this environment is synthetic" };
