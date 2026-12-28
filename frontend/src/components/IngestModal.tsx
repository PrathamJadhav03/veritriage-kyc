import { useState, type FormEvent } from "react";
import { ingestLiveCase } from "../api";
import type { CaseDetail } from "../types";

interface IngestModalProps {
  open: boolean;
  onClose: () => void;
  onIngested: (detail: CaseDetail) => void;
}

export function IngestModal({ open, onClose, onIngested }: IngestModalProps) {
  const [caseId, setCaseId] = useState(`VT-LIVE-${Math.floor(100 + Math.random() * 900)}`);
  const [fullName, setFullName] = useState("Victor Kovalenko");
  const [dob, setDob] = useState("1974-06-18");
  const [docNumber, setDocNumber] = useState("VT889900");
  const [expiryDate, setExpiryDate] = useState("2034-05-01");
  const [country, setCountry] = useState("NVR");
  const [mrz1, setMrz1] = useState("P<NVRKOVALENKO<<VICTOR<<<<<<<<<<<<<<<<<<<<<<");
  const [mrz2, setMrz2] = useState("VT889900<4NVR7406186M3405011SYN00099<<<<<<40");
  const [file, setFile] = useState<File | null>(null);
  const [useLlm, setUseLlm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) {
      setError("Select a synthetic JPEG passport image to ingest.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const parts = fullName.trim().split(/\s+/);
      const surname = parts.length > 1 ? parts[parts.length - 1] : parts[0];
      const givenNames = parts.length > 1 ? parts.slice(0, -1).join(" ") : "Alex";
      const submission = {
        case_id: caseId.trim(),
        document_type: "PASSPORT",
        issuing_country: country.trim().toUpperCase(),
        surname,
        given_names: givenNames,
        full_name: fullName.trim(),
        birth_date: dob,
        sex: "M",
        nationality: country.trim().toUpperCase(),
        document_number: docNumber.trim().toUpperCase(),
        issue_date: "2024-05-02",
        expiry_date: expiryDate,
        email: `${surname.toLowerCase()}@veritriage.invalid`,
        phone: "+1-555-0199",
        address: "100 Synthetic Plaza, Suite 1",
        mrz_lines: mrz1.trim() && mrz2.trim() ? [mrz1.trim(), mrz2.trim()] : [],
      };
      const form = new FormData();
      form.append("submission_json", JSON.stringify(submission));
      form.append("front_image", file);
      form.append("use_llm", String(useLlm));
      const detail = await ingestLiveCase(form);
      onIngested(detail);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
      <div className="w-full max-w-xl bg-[#0C0F14] border border-[#242D3D] rounded-[2px]">
        <div className="px-4 py-2.5 border-b border-[#1F2733] bg-[#0D1016] flex items-center justify-between">
          <span className="font-mono text-xs font-semibold text-slate-100">
            INGEST SYNTHETIC SPECIMEN FOR LIVE TRIAGE
          </span>
          <button
            type="button"
            onClick={onClose}
            className="font-mono text-xs text-slate-400 hover:text-white"
          >
            [Esc]
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-4 space-y-3 font-mono text-xs">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">CASE ID</label>
              <input
                value={caseId}
                onChange={(e) => setCaseId(e.target.value)}
                className="w-full bg-[#090B0E] border border-[#1F2733] px-2 py-1 text-slate-200"
              />
            </div>
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">COUNTRY (3-LETTER)</label>
              <input
                value={country}
                onChange={(e) => setCountry(e.target.value)}
                maxLength={3}
                className="w-full bg-[#090B0E] border border-[#1F2733] px-2 py-1 text-slate-200"
              />
            </div>
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">FULL NAME</label>
              <input
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full bg-[#090B0E] border border-[#1F2733] px-2 py-1 text-slate-200"
              />
            </div>
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">DOCUMENT NO.</label>
              <input
                value={docNumber}
                onChange={(e) => setDocNumber(e.target.value)}
                className="w-full bg-[#090B0E] border border-[#1F2733] px-2 py-1 text-slate-200"
              />
            </div>
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">BIRTH DATE</label>
              <input
                type="date"
                value={dob}
                onChange={(e) => setDob(e.target.value)}
                className="w-full bg-[#090B0E] border border-[#1F2733] px-2 py-1 text-slate-200"
              />
            </div>
            <div>
              <label className="block text-[10px] text-slate-400 mb-1">EXPIRY DATE</label>
              <input
                type="date"
                value={expiryDate}
                onChange={(e) => setExpiryDate(e.target.value)}
                className="w-full bg-[#090B0E] border border-[#1F2733] px-2 py-1 text-slate-200"
              />
            </div>
          </div>

          <div>
            <label className="block text-[10px] text-slate-400 mb-1">MRZ LINE 1 (44 CHARS)</label>
            <input
              value={mrz1}
              onChange={(e) => setMrz1(e.target.value)}
              className="w-full bg-[#090B0E] border border-[#1F2733] px-2 py-1 text-slate-200"
            />
          </div>
          <div>
            <label className="block text-[10px] text-slate-400 mb-1">MRZ LINE 2 (44 CHARS)</label>
            <input
              value={mrz2}
              onChange={(e) => setMrz2(e.target.value)}
              className="w-full bg-[#090B0E] border border-[#1F2733] px-2 py-1 text-slate-200"
            />
          </div>

          <div className="flex items-center justify-between gap-3 pt-1">
            <input
              type="file"
              accept="image/jpeg,image/png"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="text-slate-300 text-[11px]"
            />
            <label className="flex items-center gap-1.5 text-[11px] text-slate-300">
              <input
                type="checkbox"
                checked={useLlm}
                onChange={(e) => setUseLlm(e.target.checked)}
              />
              Run Live LLM
            </label>
          </div>

          {error && (
            <div className="p-2 border border-rose-500/50 bg-rose-500/10 text-rose-300">
              {error}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2 border-t border-[#1F2733]">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 border border-[#242D3D] text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-3 py-1.5 border border-emerald-500/45 bg-emerald-500/15 text-emerald-300 font-semibold"
            >
              {submitting ? "Triaging..." : "Submit & Triage"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
