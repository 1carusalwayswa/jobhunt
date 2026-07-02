export interface HRReview {
  verdict: "green" | "yellow" | "red";
  issues: Array<{
    severity: string;
    category: string;
    description: string;
    suggestion: string;
  }>;
}

const VERDICT_BADGE: Record<string, { label: string; color: string }> = {
  green: { label: "PASS", color: "text-emerald-400 border-emerald-400" },
  yellow: { label: "REVIEW", color: "text-amber-400 border-amber-400" },
  red: { label: "ISSUES", color: "text-red-400 border-red-400" },
};

export default function HrReviewPanel({
  review,
  onSaveLesson,
}: {
  review: HRReview;
  onSaveLesson: (rule: string) => void;
}) {
  const badge = VERDICT_BADGE[review.verdict];
  return (
    <div className="space-y-2">
      <span
        className={`inline-block px-2 py-0.5 border rounded-sm text-[11px] font-mono font-bold ${badge.color}`}
      >
        {badge.label}
      </span>
      {review.issues.map((issue, i) => (
        <div key={i} className="text-xs p-2 bg-ink-400 rounded-sm">
          <span
            className={
              issue.severity === "red" ? "text-red-400" : "text-amber-400"
            }
          >
            [{issue.category}]
          </span>{" "}
          <span className="text-ink-100">{issue.description}</span>
          <p className="text-ink-200 mt-1">Fix: {issue.suggestion}</p>
          <button
            onClick={() => onSaveLesson(issue.description)}
            className="mt-1 text-[10px] font-mono text-ink-200 border border-ink-300 rounded-sm px-1.5 py-0.5 hover:border-cy-active hover:text-cy transition-colors"
          >
            Save as Lesson
          </button>
        </div>
      ))}
    </div>
  );
}
