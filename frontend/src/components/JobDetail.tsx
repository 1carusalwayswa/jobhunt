import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { apiFetch, apiPost } from "../api/client";

interface Score {
  score: number;
  rationale: string;
  matched_skills: string;
  gated_by: string | null;
  scored_at: string;
}

interface JobFull {
  id: number;
  title: string;
  company: string;
  location: string;
  status: string;
  jd_text: string;
  fetched_at: string;
  latest_score: Score | null;
}

export default function JobDetail({ jobId, onClose }: { jobId: number; onClose: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { data: job, isLoading } = useQuery<JobFull>({
    queryKey: ["job", jobId],
    queryFn: () => apiFetch(`/jobs/${jobId}`),
  });

  const rescore = useMutation({
    mutationFn: () => apiPost(`/scanner/rescore/${jobId}`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["job", jobId] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });

  const apply = useMutation({
    mutationFn: () => apiPost<{ id: number }>(`/apply/applications`, { job_id: jobId }),
    onSuccess: (created) => {
      qc.invalidateQueries({ queryKey: ["job", jobId] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["applications"] });
      navigate("/apply", { state: { appId: created.id } });
    },
  });

  if (isLoading || !job) return (
    <div className="w-96 border-l border-cy-border pl-6">
      <p className="text-ink-100 font-mono text-sm">Loading...</p>
    </div>
  );

  const score = job.latest_score;
  const matchedSkills: string[] = score?.matched_skills
    ? (() => { try { return JSON.parse(score.matched_skills); } catch { return []; } })()
    : [];

  const scoreColor = score?.gated_by ? "#f87171" : (score?.score ?? 0) >= 70 ? "#34d399" : (score?.score ?? 0) >= 40 ? "#fbbf24" : "#4a5568";

  return (
    <div className="w-96 border-l border-cy-border pl-6 overflow-y-auto">
      <div className="flex justify-between items-center mb-4">
        <h2 className="text-base font-display font-bold text-ink-50">{job.title}</h2>
        <button onClick={onClose} className="text-ink-100 hover:text-ink-50 text-sm transition-colors">✕</button>
      </div>

      <div className="space-y-1 text-sm mb-4">
        <p><span className="text-ink-200 font-mono text-[11px] uppercase tracking-wider">Company</span> <span className="text-ink-50 ml-2">{job.company}</span></p>
        <p><span className="text-ink-200 font-mono text-[11px] uppercase tracking-wider">Location</span> <span className="text-ink-50 ml-2">{job.location}</span></p>
        <p><span className="text-ink-200 font-mono text-[11px] uppercase tracking-wider">Status</span> <span className="text-ink-50 ml-2 capitalize">{job.status}</span></p>
      </div>

      {score && (
        <div className="mb-4 card p-4 space-y-3">
          <div className="flex items-end gap-3">
            <span className="text-3xl font-mono font-bold" style={{ color: scoreColor }}>
              {score.gated_by ? "G" : score.score}
            </span>
            <span className="text-ink-100 text-sm font-mono mb-1">/ 100</span>
          </div>
          {!score.gated_by && (
            <div className="h-1 bg-ink-300 rounded-sm overflow-hidden">
              <div
                className="h-full transition-all duration-500"
                style={{ width: `${score.score}%`, backgroundColor: scoreColor }}
              />
            </div>
          )}
          {score.gated_by && (
            <p className="text-xs text-red-400 font-mono">Gated by: {score.gated_by}</p>
          )}
          <p className="text-sm text-ink-100">{score.rationale}</p>
          {matchedSkills.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {matchedSkills.map((skill: string) => (
                <span key={skill} className="px-2 py-0.5 border border-cy-border text-cy text-[11px] font-mono rounded-sm">
                  {skill}
                </span>
              ))}
            </div>
          )}
          <button
            onClick={() => rescore.mutate()}
            disabled={rescore.isPending}
            className="text-xs text-cy hover:text-cyan-300 font-mono transition-colors"
          >
            {rescore.isPending ? "Rescoring..." : "↻ Rescore"}
          </button>
          {rescore.isError && (
            <p className="text-xs text-red-400 font-mono">{(rescore.error as Error).message}</p>
          )}
        </div>
      )}

      <div>
        <h3 className="section-label mb-2">Job Description</h3>
        <div className="text-sm text-ink-100 whitespace-pre-wrap max-h-96 overflow-y-auto font-mono text-xs leading-relaxed">
          {job.jd_text}
        </div>
      </div>

      <div className="mt-4 pt-4 border-t border-cy-border">
        <button
          onClick={() => apply.mutate()}
          disabled={apply.isPending || job.status === "applied"}
          className="btn-primary w-full"
        >
          {apply.isPending ? "Creating..." : job.status === "applied" ? "Already Applied" : "Start Application"}
        </button>
      </div>
    </div>
  );
}
