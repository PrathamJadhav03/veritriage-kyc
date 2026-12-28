import { useState } from "react";
import type { CaseDetail } from "../types";

interface ForensicInspectorProps {
  detail: CaseDetail | null;
  rerunning: boolean;
  onRerunTriage: (useLlm: boolean) => void;
}

type InspectorTab = "OVERVIEW" | "MRZ" | "EXIF" | "SANCTIONS";

export function ForensicInspector({
  detail,
  rerunning,
  onRerunTriage,
}: ForensicInspectorProps) {
  const [activeTab, setActiveTab] = useState<InspectorTab>("OVERVIEW");
  const [docView, setDocView] = useState<"FRONT" | "POA">("FRONT");
  const [zoom, setZoom] = useState<1 | 1.5 | 2>(1);

  if (!detail) {
    return (
      <main className="flex-1 bg-[#090B0E] flex items-center justify-center font-mono text-xs text-slate-500">
        Select a KYC case from the triage queue to begin inspection.
      </main>
    );
  }

  const { summary, submission, latest_triage, artifact_urls } = detail;
  const { mrz, exif, sanctions, ocr_llm } = latest_triage;

  return (
    <main className="flex-1 bg-[#090B0E] flex flex-col min-w-0 min-h-0 overflow-hidden">
      {/* Applicant Subject Header */}
      <div className="px-4 py-2.5 border-b border-[#1F2733] bg-[#0C0F14] flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-sm font-semibold text-slate-100">{submission.full_name}</h1>
            <span className="font-mono text-xs text-slate-400">{summary.case_id}</span>
            {summary.archetype && (
              <span className="font-mono text-[10px] px-1.5 py-0.5 bg-[#141922] border border-[#242D3C] text-slate-400 rounded-[2px]">
                {summary.archetype}
              </span>
            )}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[11px] text-slate-400">
            <span>
              DOC <span className="text-slate-200">{submission.document_number}</span>
            </span>
            <span>
              ISSUER <span className="text-slate-200">{submission.issuing_country}</span>
            </span>
            <span>
              DOB <span className="text-slate-200 tabular-nums">{submission.birth_date}</span>
            </span>
            <span>
              EXPIRY{" "}
              <span
                className={`tabular-nums ${
                  mrz.is_expired ? "text-rose-400 font-semibold" : "text-slate-200"
                }`}
              >
                {submission.expiry_date}
              </span>
              {mrz.days_until_expiry !== null && (
                <span className="text-slate-500">
                  {" "}
                  ({mrz.days_until_expiry >= 0
                    ? `${mrz.days_until_expiry}d left`
                    : `${Math.abs(mrz.days_until_expiry)}d expired`})
                </span>
              )}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={rerunning}
            onClick={() => onRerunTriage(false)}
            className="px-2.5 py-1 border border-[#263040] bg-[#121720] hover:bg-[#1A212E] disabled:opacity-50 rounded-[2px] font-mono text-[11px] text-slate-200"
          >
            {rerunning ? "Running..." : "Re-run Rules"}
          </button>
          <button
            type="button"
            disabled={rerunning}
            onClick={() => onRerunTriage(true)}
            className="px-2.5 py-1 border border-slate-600 bg-[#18202C] hover:bg-[#212B3B] disabled:opacity-50 rounded-[2px] font-mono text-[11px] text-white"
          >
            {rerunning ? "Running..." : "Re-run + Live LLM"}
          </button>
        </div>
      </div>

      {/* Sub-navigation tabs */}
      <div className="px-4 border-b border-[#1F2733] bg-[#0B0D12] flex items-center justify-between">
        <div className="flex items-center gap-1">
          {(
            [
              { id: "OVERVIEW", label: "Evidence & Diff Matrix" },
              { id: "MRZ", label: `MRZ Inspector (${mrz.checksums_valid ? "OK" : "FAIL"})` },
              {
                id: "EXIF",
                label: `EXIF Forensics (${exif.tamper_software_detected ? "TAMPER" : exif.missing_camera_metadata ? "STRIPPED" : "OK"})`,
              },
              {
                id: "SANCTIONS",
                label: `Sanctions (${sanctions.matches.length})`,
              },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setActiveTab(t.id)}
              className={`px-3 py-2 font-mono text-[11px] border-b-2 transition-colors ${
                activeTab === t.id
                  ? "border-slate-200 text-white"
                  : "border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <span className="font-mono text-[10px] text-slate-500 hidden md:inline">
          EMAIL: {submission.email}
        </span>
      </div>

      {/* Tab Content */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {activeTab === "OVERVIEW" && (
          <>
            {/* Artifact Viewer */}
            <section className="border border-[#1F2733] bg-[#0C0F14] rounded-[2px]">
              <div className="px-3 py-2 border-b border-[#1F2733] flex items-center justify-between bg-[#0E1218]">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setDocView("FRONT")}
                    className={`px-2 py-0.5 font-mono text-[11px] rounded-[2px] border ${
                      docView === "FRONT"
                        ? "bg-[#1A2230] border-[#2E3A4E] text-white"
                        : "border-transparent text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    Identity Document (JPEG)
                  </button>
                  {artifact_urls.poa_pdf && (
                    <button
                      type="button"
                      onClick={() => setDocView("POA")}
                      className={`px-2 py-0.5 font-mono text-[11px] rounded-[2px] border ${
                        docView === "POA"
                          ? "bg-[#1A2230] border-[#2E3A4E] text-white"
                          : "border-transparent text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      Proof of Address (PDF)
                    </button>
                  )}
                </div>

                {docView === "FRONT" && (
                  <div className="flex items-center gap-1 font-mono text-[10px]">
                    <span className="text-slate-500 mr-1">ZOOM</span>
                    {([1, 1.5, 2] as const).map((z) => (
                      <button
                        key={z}
                        type="button"
                        onClick={() => setZoom(z)}
                        className={`px-1.5 py-0.5 border rounded-[2px] ${
                          zoom === z
                            ? "border-slate-400 text-white bg-[#1A2230]"
                            : "border-[#1F2733] text-slate-400"
                        }`}
                      >
                        {z}x
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="p-3 bg-[#07090C] overflow-auto max-h-[340px] flex justify-center">
                {docView === "FRONT" ? (
                  <img
                    src={artifact_urls.front_image}
                    alt={`Synthetic ID for ${submission.case_id}`}
                    style={{ width: `${zoom * 100}%`, maxWidth: zoom === 1 ? "640px" : "none" }}
                    className="border border-[#242D3B] object-contain"
                  />
                ) : (
                  <iframe
                    title={`POA PDF ${submission.case_id}`}
                    src={artifact_urls.poa_pdf}
                    className="w-full h-[300px] border border-[#242D3B] bg-white"
                  />
                )}
              </div>
            </section>

            {/* Cross-Source Diff Matrix */}
            <section className="border border-[#1F2733] bg-[#0C0F14] rounded-[2px]">
              <div className="px-3 py-2 border-b border-[#1F2733] bg-[#0E1218] flex items-center justify-between">
                <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-slate-300">
                  Cross-Zone Identity Diff Matrix
                </span>
                <span className="font-mono text-[10px] text-slate-500">
                  SUBMISSION vs MRZ vs LLM OCR
                </span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse font-mono text-xs">
                  <thead>
                    <tr className="border-b border-[#1F2733] text-[10px] text-slate-500 bg-[#0A0D12]">
                      <th className="py-1.5 px-3">FIELD</th>
                      <th className="py-1.5 px-3">SUBMITTED (VIZ)</th>
                      <th className="py-1.5 px-3">PARSED MRZ</th>
                      <th className="py-1.5 px-3">LLM OCR</th>
                      <th className="py-1.5 px-3 text-right">STATUS</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#171D26]">
                    {mrz.field_comparisons.map((fc) => {
                      const ocrMap: Record<string, string | null> = {
                        surname: ocr_llm.extracted_surname,
                        given_names: ocr_llm.extracted_given_names,
                        document_number: ocr_llm.extracted_document_number,
                        birth_date: ocr_llm.extracted_birth_date,
                        expiry_date: ocr_llm.extracted_expiry_date,
                      };
                      const ocrVal = ocrMap[fc.field_name] ?? "—";
                      return (
                        <tr
                          key={fc.field_name}
                          className={fc.matches ? "" : "bg-rose-500/10"}
                        >
                          <td className="py-1.5 px-3 text-slate-400 uppercase text-[11px]">
                            {fc.field_name}
                          </td>
                          <td className="py-1.5 px-3 text-slate-200">{fc.submitted_value ?? "—"}</td>
                          <td
                            className={`py-1.5 px-3 ${
                              fc.matches ? "text-slate-200" : "text-rose-400 font-semibold"
                            }`}
                          >
                            {fc.mrz_value ?? "—"}
                          </td>
                          <td className="py-1.5 px-3 text-slate-400">{ocrVal}</td>
                          <td className="py-1.5 px-3 text-right">
                            <span
                              className={`text-[10px] px-1.5 py-0.5 border rounded-[2px] ${
                                fc.matches
                                  ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30"
                                  : "bg-rose-500/15 text-rose-400 border-rose-500/40"
                              }`}
                            >
                              {fc.matches ? "MATCH" : "MISMATCH"}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}

        {activeTab === "MRZ" && (
          <section className="space-y-4">
            <div className="border border-[#1F2733] bg-[#0C0F14] p-3 rounded-[2px]">
              <div className="font-mono text-[11px] text-slate-400 mb-2">
                RAW ICAO 9303 {mrz.format} STRIP
              </div>
              <div className="bg-[#07090C] border border-[#1F2733] p-3 font-mono text-sm tracking-widest text-slate-100 overflow-x-auto space-y-1">
                {mrz.raw_lines.map((line, idx) => (
                  <div key={idx}>{line}</div>
                ))}
              </div>
              {mrz.parse_error && (
                <div className="mt-2 font-mono text-xs text-rose-400">{mrz.parse_error}</div>
              )}
            </div>

            {mrz.check_digits && (
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                {[
                  { label: "DOC NO. CD", ok: mrz.check_digits.document_number_valid },
                  { label: "BIRTH DATE CD", ok: mrz.check_digits.birth_date_valid },
                  { label: "EXPIRY CD", ok: mrz.check_digits.expiry_date_valid },
                  {
                    label: "PERSONAL CD",
                    ok: mrz.check_digits.personal_number_valid ?? true,
                  },
                  { label: "COMPOSITE CD", ok: mrz.check_digits.composite_valid },
                ].map((cd) => (
                  <div
                    key={cd.label}
                    className={`p-2.5 border rounded-[2px] font-mono ${
                      cd.ok
                        ? "border-[#1F2733] bg-[#0C0F14]"
                        : "border-rose-500/50 bg-rose-500/10"
                    }`}
                  >
                    <div className="text-[10px] text-slate-400">{cd.label}</div>
                    <div
                      className={`text-xs font-semibold mt-1 ${
                        cd.ok ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {cd.ok ? "VALID" : "FAILED"}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}

        {activeTab === "EXIF" && (
          <section className="space-y-4">
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-2 font-mono">
              <div className="p-2.5 border border-[#1F2733] bg-[#0C0F14] rounded-[2px]">
                <div className="text-[10px] text-slate-500">CAMERA MAKE / MODEL</div>
                <div className="text-xs text-slate-200 mt-1">
                  {exif.camera_make || exif.camera_model
                    ? `${exif.camera_make ?? ""} ${exif.camera_model ?? ""}`.trim()
                    : "MISSING (STRIPPED)"}
                </div>
              </div>
              <div
                className={`p-2.5 border rounded-[2px] ${
                  exif.tamper_software_detected
                    ? "border-rose-500/50 bg-rose-500/10"
                    : "border-[#1F2733] bg-[#0C0F14]"
                }`}
              >
                <div className="text-[10px] text-slate-500">SOFTWARE TAG</div>
                <div
                  className={`text-xs mt-1 ${
                    exif.tamper_software_detected ? "text-rose-300 font-semibold" : "text-slate-200"
                  }`}
                >
                  {exif.software_tag ?? "NONE"}
                </div>
              </div>
              <div className="p-2.5 border border-[#1F2733] bg-[#0C0F14] rounded-[2px]">
                <div className="text-[10px] text-slate-500">SHARPNESS (EDGE STD)</div>
                <div
                  className={`text-xs mt-1 tabular-nums ${
                    exif.low_sharpness_detected ? "text-amber-400 font-semibold" : "text-emerald-400"
                  }`}
                >
                  {exif.sharpness_score ?? "—"} (min 28.0)
                </div>
              </div>
              <div className="p-2.5 border border-[#1F2733] bg-[#0C0F14] rounded-[2px]">
                <div className="text-[10px] text-slate-500">TIMESTAMP DELTA</div>
                <div
                  className={`text-xs mt-1 ${
                    exif.timestamp_anomaly ? "text-amber-400 font-semibold" : "text-slate-200"
                  }`}
                >
                  {exif.timestamp_anomaly ? "ANOMALY (>24h)" : "CONSISTENT"}
                </div>
              </div>
            </div>

            <div className="border border-[#1F2733] bg-[#0C0F14] rounded-[2px]">
              <div className="px-3 py-2 border-b border-[#1F2733] font-mono text-[11px] text-slate-300 bg-[#0E1218]">
                RAW EXIF IFD TAGS ({Object.keys(exif.raw_tags).length})
              </div>
              {Object.keys(exif.raw_tags).length === 0 ? (
                <div className="p-3 font-mono text-xs text-amber-400">
                  No EXIF metadata dictionary present in image file.
                </div>
              ) : (
                <div className="divide-y divide-[#171D26] font-mono text-xs">
                  {Object.entries(exif.raw_tags).map(([k, v]) => (
                    <div key={k} className="px-3 py-1.5 flex items-center justify-between gap-4">
                      <span className="text-slate-400">{k}</span>
                      <span className="text-slate-200 truncate">{v}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        )}

        {activeTab === "SANCTIONS" && (
          <section className="border border-[#1F2733] bg-[#0C0F14] rounded-[2px]">
            <div className="px-3 py-2 border-b border-[#1F2733] bg-[#0E1218] flex items-center justify-between font-mono text-[11px]">
              <span className="text-slate-300">
                MOCK OPENSANCTIONS SCREENING — QUERY: {sanctions.screened_name.toUpperCase()}
              </span>
              <span className="text-slate-400 tabular-nums">
                MAX SCORE: {sanctions.highest_score.toFixed(1)}%
              </span>
            </div>
            {sanctions.matches.length === 0 ? (
              <div className="p-4 font-mono text-xs text-emerald-400">
                No watchlist candidates scored &gt;= 75.0% threshold.
              </div>
            ) : (
              <div className="divide-y divide-[#171D26]">
                {sanctions.matches.map((m) => (
                  <div key={m.entity_id} className="p-3 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 font-mono text-xs">
                        <span className="text-slate-100 font-semibold">{m.matched_name}</span>
                        <span className="text-slate-500">{m.entity_id}</span>
                        {m.matched_alias && (
                          <span className="text-[11px] text-slate-400">
                            via alias &ldquo;{m.matched_alias}&rdquo;
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 font-mono text-xs">
                        <span className="tabular-nums text-slate-200">
                          {m.score.toFixed(1)}%
                        </span>
                        <span
                          className={`text-[10px] px-1.5 py-0.5 border rounded-[2px] ${
                            m.classification === "CONFIRMED_HIT"
                              ? "bg-rose-500/15 text-rose-400 border-rose-500/40"
                              : "bg-amber-500/10 text-amber-400 border-amber-500/35"
                          }`}
                        >
                          {m.classification}
                        </span>
                      </div>
                    </div>
                    <div className="font-mono text-[11px] text-slate-400 flex flex-wrap gap-x-4 gap-y-1">
                      <span>ENTITY DOB: {m.entity_birth_date ?? "N/A"}</span>
                      <span>
                        DOB MATCH:{" "}
                        <span
                          className={
                            m.dob_match
                              ? "text-rose-400"
                              : m.dob_conflict
                                ? "text-emerald-400"
                                : "text-slate-300"
                          }
                        >
                          {m.dob_match ? "EXACT MATCH" : m.dob_conflict ? "CONFLICT (>2y)" : "UNKNOWN"}
                        </span>
                      </span>
                      <span>COUNTRIES: {m.entity_countries.join(", ")}</span>
                      <span>RISK: {m.risk_level}</span>
                    </div>
                    <div className="text-xs text-slate-300">{m.sanction_reason}</div>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
      </div>
    </main>
  );
}
