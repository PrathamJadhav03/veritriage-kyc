import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchCaseDetail,
  fetchCases,
  fetchHealth,
  fetchMetrics,
  fetchPolicy,
  rerunCaseTriage,
  submitCaseOverride,
} from "./api";
import { ForensicInspector } from "./components/ForensicInspector";
import { IngestModal } from "./components/IngestModal";
import { OverrideRail } from "./components/OverrideRail";
import { PolicyDrawer } from "./components/PolicyDrawer";
import { QueueSidebar } from "./components/QueueSidebar";
import { TopBar } from "./components/TopBar";
import type {
  CaseDetail,
  CaseStatus,
  CaseSummary,
  DecisionTier,
  HealthStatus,
  OverrideAction,
  QueueMetrics,
  ReviewerRole,
} from "./types";

const DEFAULT_NOTES: Record<OverrideAction, string> = {
  APPROVE: "Verified applicant identity and disambiguated screening evidence.",
  REJECT: "Rejected following manual forensic document review.",
  ESCALATE: "Escalated to L2 compliance investigation queue.",
};

const DEFAULT_REASON: Record<OverrideAction, string> = {
  APPROVE: "VERIFIED_GENUINE",
  REJECT: "CONFIRMED_FORGERY",
  ESCALATE: "L2_SUPERVISOR_EXCEPTION",
};

export default function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [metrics, setMetrics] = useState<QueueMetrics | null>(null);
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [activeDetail, setActiveDetail] = useState<CaseDetail | null>(null);

  const [tierFilter, setTierFilter] = useState<DecisionTier | "ALL">("ALL");
  const [statusFilter, setStatusFilter] = useState<CaseStatus | "ALL">("ALL");
  const [search, setSearch] = useState("");
  const [loadingQueue, setLoadingQueue] = useState(true);
  const [rerunning, setRerunning] = useState(false);

  const [analystId, setAnalystId] = useState("analyst_ops_01");
  const [reviewerRole, setReviewerRole] = useState<ReviewerRole>("L1_ANALYST");
  const [reasonCode, setReasonCode] = useState("VERIFIED_GENUINE");
  const [notes, setNotes] = useState("");
  const [submittingOverride, setSubmittingOverride] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; message: string } | null>(
    null
  );

  const [policyOpen, setPolicyOpen] = useState(false);
  const [policyContent, setPolicyContent] = useState("");
  const [ingestOpen, setIngestOpen] = useState(false);

  const searchInputRef = useRef<HTMLInputElement>(null);

  const loadQueueAndMeta = useCallback(async () => {
    setLoadingQueue(true);
    try {
      const [h, m, list] = await Promise.all([
        fetchHealth().catch(() => null),
        fetchMetrics().catch(() => null),
        fetchCases({ decision_tier: tierFilter, status: statusFilter, search }),
      ]);
      if (h) setHealth(h);
      if (m) setMetrics(m);
      setCases(list);
      setSelectedCaseId((prev) => {
        if (prev && list.some((c) => c.case_id === prev)) {
          return prev;
        }
        return list[0]?.case_id ?? null;
      });
    } catch (err) {
      setFeedback({
        type: "err",
        message: err instanceof Error ? err.message : "Failed to load queue",
      });
    } finally {
      setLoadingQueue(false);
    }
  }, [tierFilter, statusFilter, search]);

  useEffect(() => {
    void loadQueueAndMeta();
  }, [loadQueueAndMeta]);

  useEffect(() => {
    if (!selectedCaseId) {
      setActiveDetail(null);
      return;
    }
    let cancelled = false;
    setFeedback(null);
    fetchCaseDetail(selectedCaseId)
      .then((detail) => {
        if (!cancelled) {
          setActiveDetail(detail);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setFeedback({
            type: "err",
            message: err instanceof Error ? err.message : "Failed to load case detail",
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedCaseId]);

  const handleOpenPolicy = useCallback(async () => {
    setPolicyOpen(true);
    if (!policyContent) {
      try {
        const res = await fetchPolicy();
        setPolicyContent(res.content);
      } catch {
        setPolicyContent("Unable to load policy document.");
      }
    }
  }, [policyContent]);

  const handleRerunTriage = useCallback(
    async (useLlm: boolean) => {
      if (!selectedCaseId) return;
      setRerunning(true);
      setFeedback(null);
      try {
        const updated = await rerunCaseTriage(selectedCaseId, useLlm);
        setActiveDetail(updated);
        await loadQueueAndMeta();
        setFeedback({
          type: "ok",
          message: `Re-evaluated ${updated.summary.case_id}: ${updated.summary.decision_tier} (${updated.summary.risk_score}/100)`,
        });
      } catch (err) {
        setFeedback({
          type: "err",
          message: err instanceof Error ? err.message : "Triage run failed",
        });
      } finally {
        setRerunning(false);
      }
    },
    [selectedCaseId, loadQueueAndMeta]
  );

  const handleOverride = useCallback(
    async (action: OverrideAction) => {
      if (!selectedCaseId || submittingOverride) return;
      setSubmittingOverride(true);
      setFeedback(null);
      const effectiveNotes = notes.trim() || DEFAULT_NOTES[action];
      const effectiveReason = reasonCode || DEFAULT_REASON[action];
      try {
        const res = await submitCaseOverride(selectedCaseId, {
          action,
          analyst_id: analystId.trim() || "analyst_ops_01",
          reviewer_role: reviewerRole,
          reason_code: effectiveReason,
          notes: effectiveNotes,
        });
        setActiveDetail(res.case);
        setNotes("");
        setFeedback({
          type: "ok",
          message: `${action} recorded -> ${res.case.summary.status}`,
        });
        await loadQueueAndMeta();
      } catch (err) {
        setFeedback({
          type: "err",
          message: err instanceof Error ? err.message : "Override rejected",
        });
      } finally {
        setSubmittingOverride(false);
      }
    },
    [selectedCaseId, submittingOverride, notes, reasonCode, analystId, reviewerRole, loadQueueAndMeta]
  );

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      if (e.key === "Escape") {
        if (policyOpen) setPolicyOpen(false);
        if (ingestOpen) setIngestOpen(false);
        if (document.activeElement instanceof HTMLElement) {
          document.activeElement.blur();
        }
        return;
      }

      const target = e.target as HTMLElement | null;
      const tag = target?.tagName;
      if (
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        target?.isContentEditable
      ) {
        return;
      }

      if (policyOpen || ingestOpen) return;

      if (e.key === "/") {
        e.preventDefault();
        searchInputRef.current?.focus();
        return;
      }

      const key = e.key.toLowerCase();
      if (key === "j" || e.key === "ArrowDown") {
        if (cases.length === 0) return;
        e.preventDefault();
        const idx = cases.findIndex((c) => c.case_id === selectedCaseId);
        const nextIdx = idx < 0 ? 0 : Math.min(cases.length - 1, idx + 1);
        setSelectedCaseId(cases[nextIdx].case_id);
        return;
      }
      if (key === "k" || e.key === "ArrowUp") {
        if (cases.length === 0) return;
        e.preventDefault();
        const idx = cases.findIndex((c) => c.case_id === selectedCaseId);
        const prevIdx = idx <= 0 ? 0 : idx - 1;
        setSelectedCaseId(cases[prevIdx].case_id);
        return;
      }
      if (key === "a") {
        e.preventDefault();
        void handleOverride("APPROVE");
        return;
      }
      if (key === "r") {
        e.preventDefault();
        void handleOverride("REJECT");
        return;
      }
      if (key === "e") {
        e.preventDefault();
        void handleOverride("ESCALATE");
      }
    }

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [cases, selectedCaseId, policyOpen, ingestOpen, handleOverride]);

  return (
    <div className="h-screen w-screen flex flex-col overflow-hidden bg-[#090B0E] text-slate-200">
      <TopBar
        health={health}
        metrics={metrics}
        tierFilter={tierFilter}
        onTierFilterChange={setTierFilter}
        search={search}
        onSearchChange={setSearch}
        searchInputRef={searchInputRef}
        onOpenPolicy={() => void handleOpenPolicy()}
        onOpenIngest={() => setIngestOpen(true)}
        onRefresh={() => void loadQueueAndMeta()}
      />

      <div className="flex-1 flex min-h-0 overflow-hidden">
        <QueueSidebar
          cases={cases}
          selectedCaseId={selectedCaseId}
          onSelectCase={setSelectedCaseId}
          statusFilter={statusFilter}
          onStatusFilterChange={setStatusFilter}
          loading={loadingQueue}
        />

        <ForensicInspector
          detail={activeDetail}
          rerunning={rerunning}
          onRerunTriage={(useLlm) => void handleRerunTriage(useLlm)}
        />

        <OverrideRail
          detail={activeDetail}
          analystId={analystId}
          onAnalystIdChange={setAnalystId}
          reviewerRole={reviewerRole}
          onReviewerRoleChange={setReviewerRole}
          reasonCode={reasonCode}
          onReasonCodeChange={setReasonCode}
          notes={notes}
          onNotesChange={setNotes}
          submitting={submittingOverride}
          feedback={feedback}
          onSubmitOverride={(action) => void handleOverride(action)}
        />
      </div>

      <PolicyDrawer
        open={policyOpen}
        policyContent={policyContent}
        onClose={() => setPolicyOpen(false)}
      />

      <IngestModal
        open={ingestOpen}
        onClose={() => setIngestOpen(false)}
        onIngested={(detail) => {
          setSelectedCaseId(detail.summary.case_id);
          setActiveDetail(detail);
          void loadQueueAndMeta();
        }}
      />
    </div>
  );
}
