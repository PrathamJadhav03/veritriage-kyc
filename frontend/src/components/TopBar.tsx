import type { RefObject } from "react";
import type { DecisionTier, HealthStatus, QueueMetrics } from "../types";

interface TopBarProps {
  health: HealthStatus | null;
  metrics: QueueMetrics | null;
  tierFilter: DecisionTier | "ALL";
  onTierFilterChange: (tier: DecisionTier | "ALL") => void;
  search: string;
  onSearchChange: (val: string) => void;
  searchInputRef: RefObject<HTMLInputElement>;
  onOpenPolicy: () => void;
  onOpenIngest: () => void;
  onRefresh: () => void;
}

const TIER_TABS: Array<{ id: DecisionTier | "ALL"; label: string; accent: string }> = [
  { id: "ALL", label: "ALL", accent: "text-slate-200" },
  { id: "ESCALATE_L2", label: "ESCALATE_L2", accent: "text-rose-400" },
  { id: "ANALYST_REVIEW", label: "ANALYST_REVIEW", accent: "text-amber-400" },
  { id: "AUTO_CLEAR", label: "AUTO_CLEAR", accent: "text-emerald-400" },
];

export function TopBar({
  health,
  metrics,
  tierFilter,
  onTierFilterChange,
  search,
  onSearchChange,
  searchInputRef,
  onOpenPolicy,
  onOpenIngest,
  onRefresh,
}: TopBarProps) {
  const totalCount = metrics?.total_cases ?? 0;

  return (
    <header className="h-12 shrink-0 border-b border-[#1F2733] bg-[#0D1016] px-3 flex items-center justify-between gap-3">
      <div className="flex items-center gap-3 min-w-0">
        <div className="flex items-center gap-2 shrink-0">
          <div className="w-2 h-2 bg-emerald-400" />
          <span className="font-mono text-xs font-semibold tracking-wider text-slate-100">
            VERITRIAGE
          </span>
          <span className="text-[#2A3444]">|</span>
          <span className="font-mono text-[11px] text-slate-400 hidden sm:inline">
            KYC OPS WORKBENCH
          </span>
        </div>

        <nav className="flex items-center border border-[#1F2733] bg-[#090B0E] rounded-[2px] p-0.5">
          {TIER_TABS.map((tab) => {
            const count =
              tab.id === "ALL" ? totalCount : (metrics?.by_tier?.[tab.id] ?? 0);
            const active = tierFilter === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => onTierFilterChange(tab.id)}
                className={`px-2 py-1 font-mono text-[11px] rounded-[2px] transition-colors flex items-center gap-1.5 ${
                  active
                    ? "bg-[#19202C] text-white border border-[#2D3849]"
                    : "text-slate-400 hover:text-slate-200 border border-transparent"
                }`}
              >
                <span className={active ? tab.accent : ""}>{tab.label}</span>
                <span className="tabular-nums text-[10px] text-slate-500">{count}</span>
              </button>
            );
          })}
        </nav>
      </div>

      <div className="flex items-center gap-2">
        <div className="hidden xl:flex items-center gap-3 font-mono text-[11px] text-slate-400 border-r border-[#1F2733] pr-3">
          <span>
            DB:{" "}
            <span className="text-slate-200">{health?.database ?? "connecting"}</span>
          </span>
          <span>
            LLM:{" "}
            <span className={health?.ollama_online ? "text-emerald-400" : "text-slate-300"}>
              {health?.ollama_online
                ? `ollama:${health.configured_ollama_model}`
                : `${health?.llm_provider ?? "auto"} (offline/fallback)`}
            </span>
          </span>
          <span>
            AVG RISK:{" "}
            <span className="text-slate-200 tabular-nums">
              {metrics?.avg_risk_score?.toFixed(1) ?? "0.0"}
            </span>
          </span>
          <span>
            OVERRIDES:{" "}
            <span className="text-slate-200 tabular-nums">
              {metrics?.override_count ?? 0}
            </span>
          </span>
        </div>

        <div className="relative">
          <input
            ref={searchInputRef}
            type="text"
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search ID / name [/]"
            aria-label="Search cases"
            className="w-44 lg:w-56 bg-[#090B0E] border border-[#1F2733] focus:border-slate-500 focus:outline-none rounded-[2px] px-2.5 py-1 font-mono text-xs text-slate-200 placeholder:text-slate-600"
          />
        </div>

        <button
          type="button"
          onClick={onOpenIngest}
          className="px-2.5 py-1 border border-[#2A3444] bg-[#141922] hover:bg-[#1B2230] rounded-[2px] font-mono text-[11px] text-slate-200"
        >
          + Ingest
        </button>

        <button
          type="button"
          onClick={onOpenPolicy}
          className="px-2.5 py-1 border border-[#2A3444] bg-[#141922] hover:bg-[#1B2230] rounded-[2px] font-mono text-[11px] text-slate-300"
        >
          Policy v1
        </button>

        <button
          type="button"
          onClick={onRefresh}
          title="Refresh queue"
          className="px-2 py-1 border border-[#1F2733] bg-[#090B0E] hover:bg-[#141922] rounded-[2px] font-mono text-[11px] text-slate-400 hover:text-slate-200"
        >
          Sync
        </button>
      </div>
    </header>
  );
}
