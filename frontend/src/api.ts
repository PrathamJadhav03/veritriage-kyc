import type {
  CaseDetail,
  CaseStatus,
  CaseSummary,
  DecisionTier,
  HealthStatus,
  OverrideRecord,
  OverrideRequest,
  QueueMetrics,
} from "./types";

async function parseError(resp: Response): Promise<string> {
  try {
    const body = await resp.json();
    if (typeof body?.detail === "string") {
      return body.detail;
    }
    return JSON.stringify(body);
  } catch {
    return `${resp.status} ${resp.statusText}`;
  }
}

export async function fetchHealth(): Promise<HealthStatus> {
  const resp = await fetch("/health");
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchMetrics(): Promise<QueueMetrics> {
  const resp = await fetch("/api/metrics");
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchCases(params?: {
  decision_tier?: DecisionTier | "ALL";
  status?: CaseStatus | "ALL";
  search?: string;
}): Promise<CaseSummary[]> {
  const q = new URLSearchParams();
  if (params?.decision_tier && params.decision_tier !== "ALL") {
    q.set("decision_tier", params.decision_tier);
  }
  if (params?.status && params.status !== "ALL") {
    q.set("status", params.status);
  }
  if (params?.search?.trim()) {
    q.set("search", params.search.trim());
  }
  q.set("limit", "250");
  const resp = await fetch(`/api/cases?${q.toString()}`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchCaseDetail(caseId: string): Promise<CaseDetail> {
  const resp = await fetch(`/api/cases/${encodeURIComponent(caseId)}`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function rerunCaseTriage(
  caseId: string,
  useLlm: boolean
): Promise<CaseDetail> {
  const resp = await fetch(`/api/cases/${encodeURIComponent(caseId)}/triage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ use_llm: useLlm, actor: "WORKBENCH_ANALYST" }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function submitCaseOverride(
  caseId: string,
  payload: OverrideRequest
): Promise<{ override: OverrideRecord; case: CaseDetail }> {
  const resp = await fetch(`/api/cases/${encodeURIComponent(caseId)}/override`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchPolicy(): Promise<{
  version: string;
  path: string;
  content: string;
}> {
  const resp = await fetch("/api/policy");
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function ingestLiveCase(formData: FormData): Promise<CaseDetail> {
  const resp = await fetch("/api/cases/ingest", {
    method: "POST",
    body: formData,
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}
