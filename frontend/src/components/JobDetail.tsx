import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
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

  if (isLoading || !job) return (
    <div className="w-96 border-l border-slate-700 pl-6">
      <p className="text-slate-400">Loading...</p>
    </div>
  );

  const score = job.latest_score;
  const matchedSkills: string[] = score?.matched_skills
    ? (() => { try { return JSON.parse(score.matched_skills); } catch { return []; } })()
    : [];

  return (
    <div className="w-96 border-l border-slate-700 pl-6 overflow-y-auto">
      <div className="flex justify-between items-center mb-4">
        <h2 className="text-lg font-bold text-slate-200">{job.title}</h2>
        <button onClick={onClose} className="text-slate-400 hover:text-slate-200 text-lg">✕</button>
      </div>

      <div className="space-y-1 text-sm text-slate-400 mb-4">
        <p><span className="text-slate-500">Company:</span> {job.company}</p>
        <p><span className="text-slate-500">Location:</span> {job.location}</p>
        <p><span className="text-slate-500">Status:</span> <span className="capitalize">{job.status}</span></p>
      </div>

      {score && (
        <div className="mb-4 p-3 bg-slate-800 rounded-lg space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-sm font-semibold text-slate-300">Score</span>
            <span className={`text-2xl font-bold ${
              score.gated_by ? "text-red-400" : score.score >= 70 ? "text-green-400"
              : score.score >= 40 ? "text-yellow-400" : "text-slate-400"
            }`}>
              {score.gated_by ? "GATED" : score.score}
            </span>
          </div>
          {score.gated_by && (
            <p className="text-xs text-red-400">Gated by: {score.gated_by}</p>
          )}
          <p className="text-sm text-slate-400">{score.rationale}</p>
          {matchedSkills.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {matchedSkills.map((skill: string) => (
                <span key={skill} className="px-2 py-0.5 bg-blue-900/30 text-blue-400 rounded text-xs">
                  {skill}
                </span>
              ))}
            </div>
          )}
          <button
            onClick={() => rescore.mutate()}
            disabled={rescore.isPending}
            className="text-xs text-blue-400 hover:text-blue-300"
          >
            {rescore.isPending ? "Rescoring..." : "↻ Rescore"}
          </button>
        </div>
      )}

      <div>
        <h3 className="text-sm font-semibold text-slate-300 mb-2">Job Description</h3>
        <div className="text-sm text-slate-400 whitespace-pre-wrap max-h-96 overflow-y-auto">
          {job.jd_text}
        </div>
      </div>
    </div>
  );
}
