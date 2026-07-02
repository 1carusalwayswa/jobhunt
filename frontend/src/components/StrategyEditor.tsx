import { useState } from "react";

export interface JdAnalysis {
  company?: string;
  role?: string;
  seniority?: string;
  must_have_skills?: string[];
  nice_to_have_skills?: string[];
  key_themes?: string[];
}

export interface ProfileHook {
  jd_requirement: string;
  profile_evidence: string;
  strength?: "strong" | "medium" | "weak";
}

export interface Strategy {
  jd_analysis?: JdAnalysis;
  profile_hooks?: ProfileHook[];
  resume_strategy: {
    skills_to_emphasize: string[];
    experiences_to_highlight: Array<{ index: number; reason: string }>;
    positioning: string;
    gaps_to_address: string[];
  };
  cover_letter_strategy: {
    opening_hook: string;
    selling_points: string[];
    company_connection: string;
  };
}

function ListEditor({
  label,
  items,
  onChange,
}: {
  label: string;
  items: string[];
  onChange: (next: string[]) => void;
}) {
  const [draft, setDraft] = useState("");
  return (
    <div>
      <span className="text-ink-200 text-sm">{label}:</span>
      <div className="space-y-1 mt-1">
        {items.map((item, i) => (
          <div key={i} className="flex gap-2 items-center">
            <input
              value={item}
              onChange={(e) => {
                const next = [...items];
                next[i] = e.target.value;
                onChange(next);
              }}
              className="input-field flex-1 text-sm"
            />
            <button
              onClick={() => onChange(items.filter((_, j) => j !== i))}
              className="text-ink-200 hover:text-red-400 shrink-0 text-xs"
            >
              ✕
            </button>
          </div>
        ))}
        <div className="flex gap-2">
          <input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && draft.trim()) {
                onChange([...items, draft.trim()]);
                setDraft("");
              }
            }}
            placeholder="Add item..."
            className="input-field flex-1 text-xs"
          />
        </div>
      </div>
    </div>
  );
}

export default function StrategyEditor({
  strategy,
  confirming,
  onConfirm,
}: {
  strategy: Strategy;
  confirming: boolean;
  onConfirm: (edited: Strategy) => void;
}) {
  const [edited, setEdited] = useState<Strategy>(strategy);
  const rs = edited.resume_strategy;
  const cl = edited.cover_letter_strategy;

  const setResume = (patch: Partial<Strategy["resume_strategy"]>) =>
    setEdited({ ...edited, resume_strategy: { ...rs, ...patch } });
  const setCover = (patch: Partial<Strategy["cover_letter_strategy"]>) =>
    setEdited({ ...edited, cover_letter_strategy: { ...cl, ...patch } });

  return (
    <div className="space-y-4">
      <div>
        <h4 className="text-xs font-mono text-ink-200 uppercase tracking-wider mb-2">
          Resume Strategy
        </h4>
        <div className="space-y-3 text-sm">
          <div>
            <span className="text-ink-200">Positioning:</span>
            <input
              value={rs.positioning}
              onChange={(e) => setResume({ positioning: e.target.value })}
              className="input-field w-full mt-1"
            />
          </div>
          <ListEditor
            label="Skills to emphasize"
            items={rs.skills_to_emphasize}
            onChange={(next) => setResume({ skills_to_emphasize: next })}
          />
          {rs.experiences_to_highlight.length > 0 && (
            <div>
              <span className="text-ink-200 text-sm">
                Experiences to highlight:
              </span>
              <div className="space-y-1 mt-1">
                {rs.experiences_to_highlight.map((exp, i) => (
                  <div key={i} className="flex gap-2 items-center">
                    <span className="text-xs font-mono text-cy shrink-0">
                      #{exp.index}
                    </span>
                    <input
                      value={exp.reason}
                      onChange={(e) => {
                        const next = [...rs.experiences_to_highlight];
                        next[i] = { ...next[i], reason: e.target.value };
                        setResume({ experiences_to_highlight: next });
                      }}
                      className="input-field flex-1 text-sm"
                    />
                  </div>
                ))}
              </div>
            </div>
          )}
          <ListEditor
            label="Gaps to address"
            items={rs.gaps_to_address}
            onChange={(next) => setResume({ gaps_to_address: next })}
          />
        </div>
      </div>
      <div>
        <h4 className="text-xs font-mono text-ink-200 uppercase tracking-wider mb-2">
          Cover Letter Strategy
        </h4>
        <div className="space-y-3 text-sm">
          <div>
            <span className="text-ink-200">Opening hook:</span>
            <textarea
              value={cl.opening_hook}
              onChange={(e) => setCover({ opening_hook: e.target.value })}
              className="input-field w-full mt-1 min-h-[60px]"
            />
          </div>
          <ListEditor
            label="Selling points"
            items={cl.selling_points}
            onChange={(next) => setCover({ selling_points: next })}
          />
          <div>
            <span className="text-ink-200">Company connection:</span>
            <textarea
              value={cl.company_connection}
              onChange={(e) => setCover({ company_connection: e.target.value })}
              className="input-field w-full mt-1 min-h-[60px]"
            />
          </div>
        </div>
      </div>
      <button
        onClick={() => onConfirm(edited)}
        disabled={confirming}
        className="btn-primary"
      >
        {confirming ? "Saving..." : "Confirm & Generate"}
      </button>
    </div>
  );
}
