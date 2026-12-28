import { SEVERITY_STYLES, STATUS_STYLES, TIER_STYLES } from "../statusStyles";
import type {
  CaseDetail,
  OverrideAction,
  ReviewerRole,
} from "../types";

interface OverrideRailProps {
  detail: CaseDetail | null;
  analystId: string;
  onAnalystIdChange: (v: string) => void;
  reviewerRole: ReviewerRole;
  onReviewerRoleChange: (v: ReviewerRole) => void;
  reasonCode: string;
  onReasonCodeChange: (v: string) => void;
  notes: string;
  onNotesChange: (v: string) => void;
  submitting: boolean;
  feedback: { type: "ok" | "err"; message: string } | null;
  onSubmitOverride: (action: OverrideAction) => void;
}

const REASON_CODES = [
  "VERIFIED_GENUINE",
  "DOB_MISMATCH_CLEARED",
  "CONFIRMED_FORGERY",
  "SANCTIONS_CONFIRMED",
  "EXPIRED_DOCUMENT",
  "INSUFFICIENT_QUALITY",
  "L2_SUPERVISOR_EXCEPTION",
];

export function OverrideRail({
  detail,
  analystId,
  onAnalystIdChange,
  reviewerRole,
  onReviewerRoleChange,
  reasonCode,
  onReasonCodeChange,
  notes,
  onNotesChange,
  submitting,
  feedback,
  onSubmitOverride,
}: OverrideRailProps) {
  if (!detail) {
    return (
      <aside className="w-[375px] shrink-0 border-l border-[#1F2733] bg-[#0B0D12]" />
    );
  }

  const { summary, latest_triage, audit_events } = detail;
  const tierStyle = TIER_STYLES[latest_triage.decision_tier];
  const l1BlockedOnL2 =
    latest_triage.decision_tier === "ESCALATE_L2" &&
    reviewerRole !== "L2_SUPERVISOR";

  return (
    <aside className="w-[375px] shrink-0 border-l border-[#1F2733] bg-[#0B0D12] flex flex-col min-h-0 overflow-y-auto">
      {/* Decision Banner */}
      <div className="p-3 border-b border-[#1F2733] bg-[#0D1016] space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
            Automated Triage Verdict
          </span>
          <span
            className={`font-mono text-[10px] px-1.5 py-0.5 border rounded-[2px] ${
              STATUS_STYLES[summary.status]
            }`}
          >
            STATUS: {summary.status}
          </span>
        </div>

        <div className={`p-2.5 border rounded-[2px] bg-[#090B0E] ${tierStyle.border}`}>
          <div className="flex items-center justify-between">
            <span className={`font-mono text-sm font-bold tracking-wide ${tierStyle.text}`}>
              {latest_triage.decision_tier}
            </span>
            <span className="font-mono text-sm font-semibold tabular-nums text-slate-100">
              {latest_triage.risk_score}
              <span className="text-slate-500 text-xs">/100</span>
            </span>
          </div>
          <div className="w-full h-1.5 bg-[#161C26] mt-2">
            <div
              className={`h-full ${tierStyle.bar}`}
              style={{ width: `${latest_triage.risk_score}%` }}
            />
          </div>
          <div className="mt-2 flex items-center justify-between font-mono text-[10px] text-slate-500">
            <span>DET: {latest_triage.deterministic_latency_ms.toFixed(1)} ms</span>
            <span>TOT: {latest_triage.total_latency_ms.toFixed(1)} ms</span>
          </div>
        </div>

        {latest_triage.llm_overridden_by_policy && (
          <div className="p-2 border border-rose-500/50 bg-rose-500/10 rounded-[2px] font-mono text-[11px] text-rose-300">
            DETERMINISTIC OVERRIDE ACTIVE: Critical rule(s) forced ESCALATE_L2 over advisory LLM
            output ({latest_triage.ocr_llm.llm_recommended_tier ?? "N/A"}).
          </div>
        )}
      </div>

      {/* Deterministic Signals Checklist */}
      <div className="p-3 border-b border-[#1F2733] space-y-2">
        <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
          Rule &amp; Signal Trace ({latest_triage.signals.length})
        </div>
        <div className="space-y-1.5">
          {latest_triage.signals.map((sig, i) => {
            const st = SEVERITY_STYLES[sig.severity];
            return (
              <div
                key={`${sig.rule_id}-${i}`}
                className={`p-2 border rounded-[2px] bg-[#0C0F14] ${st.rowBorder}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className={`w-1.5 h-1.5 shrink-0 ${st.dot}`} />
                    <span className="font-mono text-[11px] font-semibold text-slate-200 truncate">
                      {sig.title}
                    </span>
                  </div>
                  <span className={`font-mono text-[10px] px-1 py-0.5 border rounded-[2px] ${st.badge}`}>
                    {sig.rule_id}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-400 leading-snug">{sig.detail}</p>
              </div>
            );
          })}
        </div>
      </div>

      {/* Advisory LLM Block */}
      <div className="p-3 border-b border-[#1F2733] space-y-1.5">
        <div className="flex items-center justify-between font-mono text-[10px]">
          <span className="uppercase tracking-wider text-slate-400">
            Advisory LLM Corroboration
          </span>
          <span className="text-slate-500">
            {latest_triage.ocr_llm.provider}
            {latest_triage.ocr_llm.model ? ` · ${latest_triage.ocr_llm.model}` : ""}
          </span>
        </div>
        <div className="p-2 border border-[#1F2733] bg-[#090B0E] rounded-[2px] space-y-1 font-mono text-[11px]">
          <div className="flex items-center justify-between text-slate-400">
            <span>STATUS: {latest_triage.ocr_llm.status.toUpperCase()}</span>
            <span>LEGIBILITY: {latest_triage.ocr_llm.visual_legibility.toUpperCase()}</span>
          </div>
          <p className="font-sans text-xs text-slate-300 leading-snug">
            {latest_triage.ocr_llm.narrative_summary || "No narrative emitted."}
          </p>
          {latest_triage.ocr_llm.raw_error && (
            <div className="text-[10px] text-amber-400 break-words">
              {latest_triage.ocr_llm.raw_error}
            </div>
          )}
        </div>
      </div>

      {/* Human-in-the-Loop Override Console */}
      <div className="p-3 border-b border-[#1F2733] bg-[#0D1016] space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="font-mono text-[10px] uppercase tracking-wider text-slate-300 font-semibold">
            HITL Override Console
          </span>
          <span className="font-mono text-[10px] text-slate-500">[A] [R] [E]</span>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="block font-mono text-[10px] text-slate-500 mb-1">
              ANALYST ID
            </label>
            <input
              type="text"
              value={analystId}
              onChange={(e) => onAnalystIdChange(e.target.value)}
              className="w-full bg-[#090B0E] border border-[#1F2733] rounded-[2px] px-2 py-1 font-mono text-xs text-slate-200 focus:border-slate-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="block font-mono text-[10px] text-slate-500 mb-1">
              ROLE
            </label>
            <select
              aria-label="Reviewer Role"
              value={reviewerRole}
              onChange={(e) => onReviewerRoleChange(e.target.value as ReviewerRole)}
              className="w-full bg-[#090B0E] border border-[#1F2733] rounded-[2px] px-2 py-1 font-mono text-xs text-slate-200 focus:border-slate-500 focus:outline-none"
            >
              <option value="L1_ANALYST">L1_ANALYST</option>
              <option value="L2_SUPERVISOR">L2_SUPERVISOR</option>
            </select>
          </div>
        </div>

        <div>
          <label className="block font-mono text-[10px] text-slate-500 mb-1">
            REASON CODE
          </label>
          <select
            aria-label="Reason Code"
            value={reasonCode}
            onChange={(e) => onReasonCodeChange(e.target.value)}
            className="w-full bg-[#090B0E] border border-[#1F2733] rounded-[2px] px-2 py-1 font-mono text-xs text-slate-200 focus:border-slate-500 focus:outline-none"
          >
            {REASON_CODES.map((rc) => (
              <option key={rc} value={rc}>
                {rc}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block font-mono text-[10px] text-slate-500 mb-1">
            AUDIT JUSTIFICATION NOTE
          </label>
          <textarea
            rows={2}
            value={notes}
            onChange={(e) => onNotesChange(e.target.value)}
            placeholder="Compliance rationale (min 10 chars for L2 approval)..."
            className="w-full bg-[#090B0E] border border-[#1F2733] rounded-[2px] px-2 py-1.5 text-xs text-slate-200 placeholder:text-slate-600 focus:border-slate-500 focus:outline-none"
          />
        </div>

        {l1BlockedOnL2 && (
          <div className="font-mono text-[10px] text-amber-400">
            L2_SUPERVISOR role required to approve an ESCALATE_L2 case.
          </div>
        )}

        <div className="grid grid-cols-3 gap-1.5">
          <button
            type="button"
            disabled={submitting}
            onClick={() => onSubmitOverride("APPROVE")}
            className="py-1.5 px-2 border border-emerald-500/45 bg-emerald-500/10 hover:bg-emerald-500/20 disabled:opacity-50 rounded-[2px] font-mono text-[11px] font-semibold text-emerald-300"
          >
            [A] Approve
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={() => onSubmitOverride("REJECT")}
            className="py-1.5 px-2 border border-rose-500/45 bg-rose-500/10 hover:bg-rose-500/20 disabled:opacity-50 rounded-[2px] font-mono text-[11px] font-semibold text-rose-300"
          >
            [R] Reject
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={() => onSubmitOverride("ESCALATE")}
            className="py-1.5 px-2 border border-amber-500/45 bg-amber-500/10 hover:bg-amber-500/20 disabled:opacity-50 rounded-[2px] font-mono text-[11px] font-semibold text-amber-300"
          >
            [E] Escalate
          </button>
        </div>

        {feedback && (
          <div
            role="status"
            className={`p-2 border rounded-[2px] font-mono text-[11px] ${
              feedback.type === "ok"
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                : "border-rose-500/50 bg-rose-500/10 text-rose-300"
            }`}
          >
            {feedback.message}
          </div>
        )}
      </div>

      {/* Immutable Audit Trail */}
      <div className="p-3 space-y-2">
        <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
          Immutable Audit Log ({audit_events.length})
        </div>
        <div className="space-y-1.5">
          {audit_events.map((ev) => (
            <div
              key={ev.event_id}
              className="p-2 border border-[#19202B] bg-[#090B0E] rounded-[2px] font-mono text-[10px]"
            >
              <div className="flex items-center justify-between text-slate-400">
                <span className="text-slate-200 font-semibold">{ev.event_type}</span>
                <span>{new Date(ev.created_at).toLocaleTimeString()}</span>
              </div>
              <div className="text-slate-400 mt-0.5">
                {ev.actor} ({ev.actor_role})
              </div>
              <div className="text-slate-300 mt-1 font-sans text-[11px]">{ev.summary}</div>
            </div>
          ))}
        </div>
      </div>
    </aside>
  );
}
