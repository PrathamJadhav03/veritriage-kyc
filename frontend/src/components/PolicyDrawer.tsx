interface PolicyDrawerProps {
  open: boolean;
  policyContent: string;
  onClose: () => void;
}

export function PolicyDrawer({ open, policyContent, onClose }: PolicyDrawerProps) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex justify-end">
      <div className="w-full max-w-2xl bg-[#0C0F14] border-l border-[#242D3D] h-full flex flex-col">
        <div className="px-4 py-3 border-b border-[#1F2733] bg-[#0D1016] flex items-center justify-between">
          <div>
            <div className="font-mono text-xs font-semibold text-slate-100">
              COMPLIANCE POLICY // kyc_policy_v1.md
            </div>
            <div className="font-mono text-[10px] text-slate-400">
              Deterministic rules hold strict override authority over advisory LLM outputs.
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="px-2.5 py-1 border border-[#2A3444] bg-[#141922] hover:bg-[#1B2230] rounded-[2px] font-mono text-xs text-slate-300"
          >
            [Esc] Close
          </button>
        </div>

        <pre className="flex-1 overflow-y-auto p-4 font-mono text-xs text-slate-300 whitespace-pre-wrap leading-relaxed">
          {policyContent || "Loading policy..."}
        </pre>
      </div>
    </div>
  );
}
