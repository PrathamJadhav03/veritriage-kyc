import type { CaseStatus, DecisionTier, SignalSeverity } from "./types";

export const TIER_STYLES: Record<
  DecisionTier,
  { badge: string; border: string; bar: string; text: string; label: string }
> = {
  AUTO_CLEAR: {
    badge: "bg-emerald-500/10 text-emerald-400 border-emerald-500/35",
    border: "border-emerald-500/40",
    bar: "bg-emerald-500",
    text: "text-emerald-400",
    label: "AUTO_CLEAR",
  },
  ANALYST_REVIEW: {
    badge: "bg-amber-500/10 text-amber-400 border-amber-500/35",
    border: "border-amber-500/40",
    bar: "bg-amber-500",
    text: "text-amber-400",
    label: "ANALYST_REVIEW",
  },
  ESCALATE_L2: {
    badge: "bg-rose-500/10 text-rose-400 border-rose-500/40",
    border: "border-rose-500/50",
    bar: "bg-rose-500",
    text: "text-rose-400",
    label: "ESCALATE_L2",
  },
};

export const STATUS_STYLES: Record<CaseStatus, string> = {
  OPEN: "bg-amber-500/10 text-amber-300 border-amber-500/30",
  APPROVED: "bg-emerald-500/10 text-emerald-300 border-emerald-500/30",
  REJECTED: "bg-rose-500/10 text-rose-300 border-rose-500/35",
  ESCALATED_L2: "bg-rose-500/15 text-rose-300 border-rose-500/45",
};

export const SEVERITY_STYLES: Record<
  SignalSeverity,
  { dot: string; badge: string; rowBorder: string }
> = {
  PASS: {
    dot: "bg-emerald-500",
    badge: "bg-emerald-500/10 text-emerald-400 border-emerald-500/30",
    rowBorder: "border-[#1F2733]",
  },
  WARN: {
    dot: "bg-amber-500",
    badge: "bg-amber-500/10 text-amber-400 border-amber-500/30",
    rowBorder: "border-amber-500/30",
  },
  CRITICAL: {
    dot: "bg-rose-500",
    badge: "bg-rose-500/10 text-rose-400 border-rose-500/40",
    rowBorder: "border-rose-500/40",
  },
};
