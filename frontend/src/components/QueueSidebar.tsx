import { STATUS_STYLES, TIER_STYLES } from "../statusStyles";
import type { CaseStatus, CaseSummary } from "../types";

interface QueueSidebarProps {
  cases: CaseSummary[];
  selectedCaseId: string | null;
  onSelectCase: (caseId: string) => void;
  statusFilter: CaseStatus | "ALL";
  onStatusFilterChange: (status: CaseStatus | "ALL") => void;
  loading: boolean;
}

const STATUS_OPTIONS: Array<CaseStatus | "ALL"> = [
  "ALL",
  "OPEN",
  "ESCALATED_L2",
  "APPROVED",
  "REJECTED",
];

export function QueueSidebar({
  cases,
  selectedCaseId,
  onSelectCase,
  statusFilter,
  onStatusFilterChange,
  loading,
}: QueueSidebarProps) {
  return (
    <aside className="w-[330px] shrink-0 border-r border-[#1F2733] bg-[#0B0D12] flex flex-col min-h-0">
      <div className="px-3 py-2 border-b border-[#1F2733] flex items-center justify-between gap-2 bg-[#0D1016]">
        <div className="flex items-center gap-2">
          <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            Triage Queue
          </span>
          <span className="font-mono text-[10px] px-1.5 py-0.5 bg-[#141922] border border-[#1F2733] text-slate-400 tabular-nums">
            {cases.length}
          </span>
        </div>

        <select
          aria-label="Filter by case status"
          value={statusFilter}
          onChange={(e) => onStatusFilterChange(e.target.value as CaseStatus | "ALL")}
          className="bg-[#090B0E] border border-[#1F2733] rounded-[2px] px-1.5 py-0.5 font-mono text-[10px] text-slate-300 focus:outline-none"
        >
          {STATUS_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>
              {opt}
            </option>
          ))}
        </select>
      </div>

      <div className="px-3 py-1.5 border-b border-[#171D26] bg-[#090B0E] flex items-center justify-between font-mono text-[10px] text-slate-500">
        <span>SUBJECT / CASE</span>
        <span>RISK / STATE</span>
      </div>

      <div className="flex-1 overflow-y-auto divide-y divide-[#161C25]">
        {loading && cases.length === 0 ? (
          <div className="p-4 font-mono text-xs text-slate-500">Loading queue...</div>
        ) : cases.length === 0 ? (
          <div className="p-4 font-mono text-xs text-slate-500">
            No cases match active filters.
          </div>
        ) : (
          cases.map((item) => {
            const selected = item.case_id === selectedCaseId;
            const tierStyle = TIER_STYLES[item.decision_tier];
            return (
              <button
                key={item.case_id}
                type="button"
                onClick={() => onSelectCase(item.case_id)}
                data-case-id={item.case_id}
                className={`w-full text-left px-3 py-2.5 transition-colors border-l-2 ${
                  selected
                    ? "bg-[#141A24] border-l-slate-200"
                    : "bg-transparent hover:bg-[#10141C] border-l-transparent"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="font-mono text-[11px] font-semibold text-slate-200">
                        {item.case_id}
                      </span>
                      <span className="font-mono text-[10px] text-slate-500">
                        {item.issuing_country}
                      </span>
                      {item.llm_overridden_by_policy && (
                        <span
                          title="Deterministic policy overruled LLM"
                          className="font-mono text-[9px] px-1 bg-rose-500/15 text-rose-300 border border-rose-500/40"
                        >
                          POL-OVR
                        </span>
                      )}
                    </div>
                    <div className="text-xs font-medium text-slate-200 truncate mt-0.5">
                      {item.full_name}
                    </div>
                  </div>

                  <div className="text-right shrink-0">
                    <div className={`font-mono text-xs font-semibold tabular-nums ${tierStyle.text}`}>
                      {item.risk_score}
                    </div>
                    <div className="w-12 h-1 bg-[#1A212D] mt-1">
                      <div
                        className={`h-full ${tierStyle.bar}`}
                        style={{ width: `${item.risk_score}%` }}
                      />
                    </div>
                  </div>
                </div>

                <div className="mt-2 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1 flex-wrap">
                    <span
                      className={`font-mono text-[10px] px-1.5 py-0.5 border rounded-[2px] ${tierStyle.badge}`}
                    >
                      {item.decision_tier}
                    </span>
                    <span
                      className={`font-mono text-[10px] px-1.5 py-0.5 border rounded-[2px] ${
                        STATUS_STYLES[item.status]
                      }`}
                    >
                      {item.status}
                    </span>
                  </div>
                  <span className="font-mono text-[10px] text-slate-500 truncate max-w-[92px]">
                    {item.triggered_rules[0] ?? "CLEAR"}
                  </span>
                </div>
              </button>
            );
          })
        )}
      </div>

      <div className="px-3 py-1.5 border-t border-[#1F2733] bg-[#0D1016] font-mono text-[10px] text-slate-500 flex items-center justify-between">
        <span>[J / K] Next / Prev</span>
        <span>[/] Search</span>
      </div>
    </aside>
  );
}
