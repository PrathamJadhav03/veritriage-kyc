import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { CaseDetail, CaseSummary, HealthStatus, QueueMetrics } from "./types";

const MOCK_HEALTH: HealthStatus = {
  status: "ok",
  environment: "development",
  database: "postgresql",
  cases_loaded: 2,
  llm_provider: "auto",
  ollama_online: false,
  ollama_models: [],
  configured_ollama_model: "qwen2.5vl:7b",
};

const MOCK_METRICS: QueueMetrics = {
  total_cases: 2,
  by_tier: { ESCALATE_L2: 1, ANALYST_REVIEW: 1, AUTO_CLEAR: 0 },
  by_status: { ESCALATED_L2: 1, OPEN: 1, APPROVED: 0, REJECTED: 0 },
  override_count: 0,
  llm_override_by_policy_count: 1,
  avg_risk_score: 64.5,
};

const MOCK_CASES: CaseSummary[] = [
  {
    case_id: "VT-0002",
    full_name: "Victor Kovalenko",
    document_type: "PASSPORT",
    issuing_country: "NVR",
    archetype: "MRZ_CHECKSUM_TAMPER",
    decision_tier: "ESCALATE_L2",
    status: "ESCALATED_L2",
    risk_score: 88,
    triggered_rules: ["DET-MRZ-01"],
    llm_overridden_by_policy: true,
    created_at: "2026-12-28T10:00:00Z",
    updated_at: "2026-12-28T10:00:00Z",
  },
  {
    case_id: "VT-0007",
    full_name: "Marcus Vance",
    document_type: "PASSPORT",
    issuing_country: "VER",
    archetype: "SANCTIONS_NAME_COLLISION",
    decision_tier: "ANALYST_REVIEW",
    status: "OPEN",
    risk_score: 41,
    triggered_rules: ["DET-SANC-02"],
    llm_overridden_by_policy: false,
    created_at: "2026-12-28T10:00:00Z",
    updated_at: "2026-12-28T10:00:00Z",
  },
];

function makeDetail(summary: CaseSummary): CaseDetail {
  return {
    summary,
    submission: {
      case_id: summary.case_id,
      document_type: "PASSPORT",
      issuing_country: summary.issuing_country,
      surname: summary.full_name.split(" ")[1] ?? "Doe",
      given_names: summary.full_name.split(" ")[0] ?? "Jane",
      full_name: summary.full_name,
      birth_date: "1992-05-01",
      sex: "M",
      nationality: summary.issuing_country,
      document_number: "VT112233",
      issue_date: "2024-01-01",
      expiry_date: "2034-01-01",
      email: "test@veritriage.invalid",
      phone: "+1-555-0100",
      address: "100 Meridian Way",
      mrz_lines: ["P<NVR...", "VT112233..."],
      artifacts: { front_image: "front.jpg" },
    },
    latest_triage: {
      case_id: summary.case_id,
      decision_tier: summary.decision_tier,
      risk_score: summary.risk_score,
      llm_overridden_by_policy: summary.llm_overridden_by_policy,
      triggered_rules: summary.triggered_rules,
      signals: [
        {
          rule_id: summary.triggered_rules[0] ?? "CLEAR-01",
          category: "MRZ",
          severity: summary.decision_tier === "ESCALATE_L2" ? "CRITICAL" : "WARN",
          code: "TEST_CODE",
          title: "Check Signal",
          detail: "Deterministic rule detail",
          evidence: {},
        },
      ],
      mrz: {
        present: true,
        format: "TD3",
        raw_lines: ["P<NVR...", "VT112233..."],
        checksums_valid: summary.decision_tier !== "ESCALATE_L2",
        check_digits: null,
        parsed_fields: {},
        field_comparisons: [
          {
            field_name: "surname",
            submitted_value: "Vance",
            mrz_value: "Vance",
            matches: true,
          },
        ],
        mismatches: [],
        is_expired: false,
        days_until_expiry: 2500,
        parse_error: null,
      },
      exif: {
        exif_present: true,
        camera_make: "Apple",
        camera_model: "iPhone 15 Pro",
        software_tag: "17.4.1",
        datetime_original: null,
        datetime_modified: null,
        tamper_software_detected: false,
        matched_tamper_signatures: [],
        timestamp_anomaly: false,
        missing_camera_metadata: false,
        image_width: 1000,
        image_height: 640,
        sharpness_score: 54.5,
        low_sharpness_detected: false,
        raw_tags: {},
      },
      sanctions: {
        screened_name: summary.full_name,
        highest_score: 88,
        confirmed_hit: false,
        review_required: summary.decision_tier === "ANALYST_REVIEW",
        matches: [],
      },
      ocr_llm: {
        provider: "skipped",
        model: null,
        status: "skipped",
        latency_ms: 0,
        extracted_surname: null,
        extracted_given_names: null,
        extracted_document_number: null,
        extracted_birth_date: null,
        extracted_expiry_date: null,
        visual_legibility: "unknown",
        llm_recommended_tier: "AUTO_CLEAR",
        visual_anomalies: [],
        ocr_mismatches: [],
        narrative_summary: "Skipped.",
        raw_error: null,
      },
      deterministic_latency_ms: 6.4,
      total_latency_ms: 6.5,
      policy_version: "kyc_policy_v1",
      evaluated_at: "2026-12-28T10:00:00Z",
    },
    overrides: [],
    audit_events: [],
    artifact_urls: { front_image: `/api/artifacts/${summary.case_id}/front.jpg` },
  };
}

describe("VeriTriage Operational Workbench", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders queue, deterministic override banner, keyboard J navigation, and A override", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/health") return new Response(JSON.stringify(MOCK_HEALTH));
      if (url === "/api/metrics") return new Response(JSON.stringify(MOCK_METRICS));
      if (url.startsWith("/api/cases?")) return new Response(JSON.stringify(MOCK_CASES));
      if (url === "/api/cases/VT-0002") return new Response(JSON.stringify(makeDetail(MOCK_CASES[0])));
      if (url === "/api/cases/VT-0007") return new Response(JSON.stringify(makeDetail(MOCK_CASES[1])));
      if (url === "/api/cases/VT-0007/override" && init?.method === "POST") {
        const updated: CaseSummary = { ...MOCK_CASES[1], status: "APPROVED" };
        return new Response(
          JSON.stringify({
            override: {
              override_id: "ovr-1",
              case_id: "VT-0007",
              action: "APPROVE",
              previous_status: "OPEN",
              new_status: "APPROVED",
              previous_tier: "ANALYST_REVIEW",
              analyst_id: "analyst_ops_01",
              reviewer_role: "L1_ANALYST",
              reason_code: "VERIFIED_GENUINE",
              notes: "Verified applicant identity and disambiguated screening evidence.",
              created_at: "2026-12-28T10:05:00Z",
            },
            case: makeDetail(updated),
          })
        );
      }
      return new Response("Not found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    expect(await screen.findByText(/DETERMINISTIC OVERRIDE ACTIVE/i)).toBeInTheDocument();

    // Typing 'j' inside search input must NOT change selected case
    const searchInput = screen.getByLabelText("Search cases");
    searchInput.focus();
    fireEvent.keyDown(searchInput, { key: "j" });
    expect(screen.getByRole("heading", { name: "Victor Kovalenko" })).toBeInTheDocument();

    // Pressing 'j' globally advances to VT-0007 (Marcus Vance)
    searchInput.blur();
    fireEvent.keyDown(window, { key: "j" });
    expect(await screen.findByRole("heading", { name: "Marcus Vance" })).toBeInTheDocument();

    // Pressing 'a' globally submits APPROVE on VT-0007
    fireEvent.keyDown(window, { key: "a" });
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent("APPROVE recorded -> APPROVED");
    });

    // Pressing 'e' globally escalates active case
    fireEvent.keyDown(window, { key: "e" });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/cases/VT-0007/override",
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("surfaces 403 L2 supervisor error when L1 attempts to approve ESCALATE_L2", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/health") return new Response(JSON.stringify(MOCK_HEALTH));
      if (url === "/api/metrics") return new Response(JSON.stringify(MOCK_METRICS));
      if (url.startsWith("/api/cases?")) return new Response(JSON.stringify(MOCK_CASES));
      if (url === "/api/cases/VT-0002") return new Response(JSON.stringify(makeDetail(MOCK_CASES[0])));
      if (url === "/api/cases/VT-0002/override" && init?.method === "POST") {
        return new Response(
          JSON.stringify({ detail: "Approving an ESCALATE_L2 case requires L2_SUPERVISOR role." }),
          { status: 403 }
        );
      }
      return new Response("Not found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    expect(await screen.findByText(/L2_SUPERVISOR role required/i)).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "a" });
    await waitFor(() => {
      expect(screen.getByRole("status")).toHaveTextContent(
        "Approving an ESCALATE_L2 case requires L2_SUPERVISOR role."
      );
    });
  });
});
