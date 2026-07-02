import { Strategy } from "./StrategyEditor";

const STRENGTH_STYLE: Record<string, string> = {
  strong: "text-emerald-400 border-emerald-400/40",
  medium: "text-amber-400 border-amber-400/40",
  weak: "text-ink-200 border-cy-border",
};

function ChipRow({ label, items, accent }: { label: string; items?: string[]; accent?: boolean }) {
  if (!items || items.length === 0) return null;
  return (
    <div className="flex items-baseline gap-2">
      <span className="text-[10px] font-mono uppercase tracking-wider text-ink-200 shrink-0 w-24">
        {label}
      </span>
      <div className="flex flex-wrap gap-1">
        {items.map((s) => (
          <span
            key={s}
            className={`px-2 py-0.5 border text-[11px] font-mono rounded-sm ${
              accent ? "border-cy-border text-cy" : "border-cy-border/60 text-ink-100"
            }`}
          >
            {s}
          </span>
        ))}
      </div>
    </div>
  );
}

export default function StrategyPreview({ strategy }: { strategy: Strategy }) {
  const jd = strategy.jd_analysis;
  const hooks = strategy.profile_hooks ?? [];
  const rs = strategy.resume_strategy;
  const cl = strategy.cover_letter_strategy;

  return (
    <div className="space-y-4">
      {jd && (
        <div className="card p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="section-label">Job Overview</h4>
            {jd.seniority && (
              <span className="text-[10px] font-mono uppercase tracking-wider text-cy border border-cy-border rounded-sm px-2 py-0.5">
                {jd.seniority}
              </span>
            )}
          </div>
          {(jd.role || jd.company) && (
            <div className="font-display font-medium text-ink-50">
              {jd.role}
              {jd.company && <span className="text-ink-100"> · {jd.company}</span>}
            </div>
          )}
          <div className="space-y-2">
            <ChipRow label="Must-have" items={jd.must_have_skills} accent />
            <ChipRow label="Nice-to-have" items={jd.nice_to_have_skills} />
            <ChipRow label="Themes" items={jd.key_themes} />
          </div>
        </div>
      )}

      {hooks.length > 0 && (
        <div className="card p-4 space-y-3">
          <h4 className="section-label">Profile Hooks</h4>
          <div className="space-y-2">
            {hooks.map((h, i) => (
              <div key={i} className="flex items-start gap-2 text-sm">
                <span
                  className={`shrink-0 mt-0.5 text-[9px] font-mono uppercase tracking-wider border rounded-sm px-1.5 py-0.5 ${
                    STRENGTH_STYLE[h.strength ?? "medium"] ?? STRENGTH_STYLE.medium
                  }`}
                >
                  {h.strength ?? "medium"}
                </span>
                <div className="min-w-0">
                  <div className="text-ink-50">{h.jd_requirement}</div>
                  <div className="text-xs text-ink-100 mt-0.5">{h.profile_evidence}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="card p-4 space-y-4">
        <h4 className="section-label">Generation Plan</h4>
        {rs && (
          <div className="space-y-2 text-sm">
            <span className="text-[10px] font-mono uppercase tracking-wider text-ink-200">
              Resume
            </span>
            {rs.positioning && <p className="text-cy">{rs.positioning}</p>}
            <ChipRow label="Emphasize" items={rs.skills_to_emphasize} accent />
            {(rs.experiences_to_highlight ?? []).length > 0 && (
              <ul className="space-y-1 text-ink-100">
                {rs.experiences_to_highlight.map((exp, i) => (
                  <li key={i} className="flex gap-2">
                    <span className="text-cy font-mono text-xs shrink-0 mt-0.5">#{exp.index}</span>
                    <span>{exp.reason}</span>
                  </li>
                ))}
              </ul>
            )}
            {(rs.gaps_to_address ?? []).length > 0 && (
              <div className="text-xs text-amber-400/90">
                Gaps: {rs.gaps_to_address.join(" · ")}
              </div>
            )}
          </div>
        )}
        {cl && (
          <div className="space-y-2 text-sm border-t border-cy-border/50 pt-3">
            <span className="text-[10px] font-mono uppercase tracking-wider text-ink-200">
              Cover Letter
            </span>
            {cl.opening_hook && <p className="text-ink-50">{cl.opening_hook}</p>}
            {(cl.selling_points ?? []).length > 0 && (
              <ul className="list-disc list-inside space-y-0.5 text-ink-100">
                {cl.selling_points.map((p, i) => (
                  <li key={i}>{p}</li>
                ))}
              </ul>
            )}
            {cl.company_connection && (
              <p className="text-xs text-ink-100 italic">{cl.company_connection}</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
