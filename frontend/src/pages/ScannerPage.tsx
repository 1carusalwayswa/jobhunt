import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPut, apiPost } from "../api/client";
import SearchConfig from "../components/SearchConfig";
import JobDetail from "../components/JobDetail";
import ScoringRules from "../components/ScoringRules";

interface Score {
  id: number;
  score: number;
  rationale: string;
  matched_skills: string;
  gated_by: string | null;
}

interface Job {
  id: number;
  title: string;
  company: string;
  location: string;
  status: string;
  lane?: string;
  maybe_applied?: boolean;
  fetched_at: string;
  jd_text: string;
  latest_score: Score | null;
}

interface ScannerStatus {
  enabled: boolean;
  interval_hours: number;
  running: boolean;
}

const STATUS_TABS = ["all", "new", "shortlisted", "ignored", "applied"] as const;

export default function ScannerPage() {
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [selectedJobId, setSelectedJobId] = useState<number | null>(null);
  const [showRules, setShowRules] = useState(false);
  const [showConfig, setShowConfig] = useState(false);
  const [showScanForm, setShowScanForm] = useState(false);
  const [scanForm, setScanForm] = useState({ title: "", company: "", location: "", jd_text: "" });

  const [sortBy, setSortBy] = useState<"fetched_at" | "score">("fetched_at");

  const { data: jobsData, isLoading } = useQuery<{ jobs: Job[]; total: number }>({
    queryKey: ["jobs", statusFilter, sortBy],
    queryFn: () => {
      const params = new URLSearchParams();
      if (statusFilter !== "all") params.set("status", statusFilter);
      if (sortBy !== "fetched_at") params.set("sort_by", sortBy);
      const qs = params.toString();
      return apiFetch(`/jobs${qs ? `?${qs}` : ""}`);
    },
  });

  const { data: scanStatus } = useQuery<ScannerStatus>({
    queryKey: ["scanner-status"],
    queryFn: () => apiFetch("/scanner/status"),
  });

  const { data: settingsData } = useQuery<{ llm: { provider: string; api_key: string | null } }>({
    queryKey: ["settings"],
    queryFn: () => apiFetch("/settings"),
  });
  const llmMissing =
    settingsData != null &&
    ["claude", "openai"].includes(settingsData.llm.provider) &&
    !settingsData.llm.api_key;

  const updateStatus = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) =>
      apiPut(`/jobs/${id}/status`, { status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const scan = useMutation({
    mutationFn: (body: typeof scanForm) => apiPost("/scanner/scan", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["jobs"] });
      setShowScanForm(false);
      setScanForm({ title: "", company: "", location: "", jd_text: "" });
    },
  });

  const toggleAutoScan = useMutation({
    mutationFn: (enabled: boolean) => apiPut("/scanner/auto-scan", { enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["scanner-status"] }),
  });

  const fetchNow = useMutation({
    mutationFn: () => apiPost<{ fetched: number; new: number }>("/scanner/fetch", {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const cleanup = useMutation({
    mutationFn: (threshold: number) =>
      apiPost<{ ignored: number; gated: number; low_score: number }>("/scanner/cleanup", { threshold }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const rescoreUnscored = useMutation({
    mutationFn: () => apiPost<{ rescored: number }>("/scanner/rescore-unscored", {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const [minScore, setMinScore] = useState(0);

  const jobs = (jobsData?.jobs ?? []).filter((j) => {
    if (minScore <= 0) return true;
    const s = j.latest_score;
    if (!s || s.gated_by) return false;
    return s.score >= minScore;
  });

  return (
    <div className="flex gap-6 h-full">
      <div className="flex-1 space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-xl font-display font-bold text-ink-50">Scanner</h1>
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-2 text-sm text-ink-100 font-mono text-xs">
              <input
                type="checkbox"
                checked={scanStatus?.enabled ?? false}
                onChange={(e) => toggleAutoScan.mutate(e.target.checked)}
                className="rounded-sm accent-cyan-400"
              />
              Auto-scan
            </label>
            <button
              onClick={() => fetchNow.mutate()}
              disabled={fetchNow.isPending}
              className="btn-primary text-xs"
            >
              {fetchNow.isPending ? "Fetching..." : "Fetch Now"}
            </button>
            {fetchNow.isSuccess && (
              <span className="text-xs font-mono text-emerald-400">
                +{(fetchNow.data as { new: number }).new} new
              </span>
            )}
            <button
              onClick={() => rescoreUnscored.mutate()}
              disabled={rescoreUnscored.isPending}
              className="text-xs text-cy hover:text-cyan-300 font-mono transition-colors"
              title="LLM-score up to 50 unscored jobs"
            >
              {rescoreUnscored.isPending ? "Scoring..." : "Score Unscored"}
            </button>
            {rescoreUnscored.isSuccess && (
              <span className="text-xs font-mono text-emerald-400">
                +{rescoreUnscored.data.rescored} scored
              </span>
            )}
            {rescoreUnscored.isError && (
              <span className="text-xs font-mono text-red-400">
                {(rescoreUnscored.error as Error).message}
              </span>
            )}
            <button
              onClick={() => cleanup.mutate(40)}
              disabled={cleanup.isPending}
              className="text-xs text-red-400 hover:text-red-300 font-mono transition-colors"
              title="Ignore all gated + score<40 jobs"
            >
              {cleanup.isPending ? "Cleaning..." : "🧹 Cleanup"}
            </button>
            {cleanup.isSuccess && (
              <span className="text-xs font-mono text-amber-400">
                -{(cleanup.data as { ignored: number }).ignored}
              </span>
            )}
            <button
              onClick={() => { setShowConfig(!showConfig); if (showRules) setShowRules(false); }}
              className={`btn-ghost text-xs ${showConfig ? "border-cy-active text-cy" : ""}`}
            >
              Config
            </button>
            <button
              onClick={() => { setShowRules(!showRules); if (showConfig) setShowConfig(false); }}
              className={`btn-ghost text-xs ${showRules ? "border-cy-active text-cy" : ""}`}
            >
              Rules
            </button>
            <button
              onClick={() => setShowScanForm(!showScanForm)}
              className="btn-ghost text-xs"
            >
              + Add Job
            </button>
          </div>
        </div>

        {llmMissing && (
          <div className="card p-3 flex items-center justify-between text-xs font-mono">
            <span className="text-amber-400">
              LLM not configured — new jobs will score 0 (gate rules only).
            </span>
            <Link to="/settings" className="text-cy hover:text-cyan-300 transition-colors">
              Configure in Settings →
            </Link>
          </div>
        )}

        {showScanForm && (
          <div className="card p-4 space-y-3">
            <div className="grid grid-cols-3 gap-3">
              <input
                placeholder="Job Title"
                value={scanForm.title}
                onChange={(e) => setScanForm({ ...scanForm, title: e.target.value })}
                className="input-field"
              />
              <input
                placeholder="Company"
                value={scanForm.company}
                onChange={(e) => setScanForm({ ...scanForm, company: e.target.value })}
                className="input-field"
              />
              <input
                placeholder="Location"
                value={scanForm.location}
                onChange={(e) => setScanForm({ ...scanForm, location: e.target.value })}
                className="input-field"
              />
            </div>
            <textarea
              placeholder="Paste job description here..."
              value={scanForm.jd_text}
              onChange={(e) => setScanForm({ ...scanForm, jd_text: e.target.value })}
              rows={6}
              className="input-field resize-none"
            />
            <button
              onClick={() => scan.mutate(scanForm)}
              disabled={!scanForm.title || !scanForm.jd_text || scan.isPending}
              className="btn-primary"
            >
              {scan.isPending ? "Scanning..." : "Scan & Score"}
            </button>
          </div>
        )}

        <div className="flex gap-1 border-b border-cy-border">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab}
              onClick={() => setStatusFilter(tab)}
              className={`px-4 py-2 text-xs font-display font-medium tracking-[0.1em] uppercase border-b-2 transition-colors duration-200 ${
                statusFilter === tab
                  ? "border-cy text-cy"
                  : "border-transparent text-ink-100 hover:text-ink-50"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-3 text-xs font-mono text-ink-200">
          <span>Min score:</span>
          {[0, 30, 40, 50, 60, 70].map((v) => (
            <button
              key={v}
              onClick={() => setMinScore(v)}
              className={`px-2 py-0.5 rounded-sm transition-colors ${
                minScore === v ? "bg-cy-dim text-cy border border-cy-active" : "hover:text-ink-50"
              }`}
            >
              {v === 0 ? "All" : `${v}+`}
            </button>
          ))}
          <span className="ml-4">Sort:</span>
          {([["fetched_at", "Newest"], ["score", "Score"]] as const).map(([v, label]) => (
            <button
              key={v}
              onClick={() => setSortBy(v)}
              className={`px-2 py-0.5 rounded-sm transition-colors ${
                sortBy === v ? "bg-cy-dim text-cy border border-cy-active" : "hover:text-ink-50"
              }`}
            >
              {label}
            </button>
          ))}
          <span className="ml-auto text-ink-100">{jobs.length} / {jobsData?.total ?? 0}</span>
        </div>

        {isLoading ? (
          <div className="text-ink-100 font-mono text-sm">Loading...</div>
        ) : jobs.length === 0 ? (
          <div className="text-ink-200 text-center py-12 font-mono text-sm">
            No jobs found. Click &quot;+ Add Job&quot; to scan a job description.
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left border-b border-cy-border">
                <th className="pb-2 section-label">Score</th>
                <th className="pb-2 section-label">Title</th>
                <th className="pb-2 section-label">Company</th>
                <th className="pb-2 section-label">Lane</th>
                <th className="pb-2 section-label">Status</th>
                <th className="pb-2 section-label">Actions</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => {
                const score = job.latest_score?.score;
                const gated = !!job.latest_score?.gated_by;
                const scoreColor = gated ? "#f87171" : (score ?? 0) >= 70 ? "#34d399" : (score ?? 0) >= 40 ? "#fbbf24" : "#4a5568";
                return (
                  <tr
                    key={job.id}
                    onClick={() => setSelectedJobId(job.id)}
                    className={`border-b border-cy-border/50 cursor-pointer transition-colors duration-150 hover:bg-cy-dim ${
                      selectedJobId === job.id ? "bg-cy-dim" : ""
                    }`}
                  >
                    <td className="py-3 w-24">
                      <div className="flex items-center gap-2">
                        <div className="w-8 text-right font-mono text-xs font-medium" style={{ color: scoreColor }}>
                          {gated ? "G" : score ?? "–"}
                        </div>
                        {!gated && score != null && (
                          <div className="flex-1 h-0.5 bg-ink-300 rounded-sm overflow-hidden">
                            <div className="h-full rounded-sm transition-all" style={{ width: `${score}%`, backgroundColor: scoreColor }} />
                          </div>
                        )}
                      </div>
                    </td>
                    <td className="py-3 text-ink-50">{job.title}</td>
                    <td className="py-3 text-ink-100">{job.company}</td>
                    <td className="py-3">
                      <span className="text-ink-100 font-mono text-[10px]">{job.lane ?? ""}</span>
                    </td>
                    <td className="py-3">
                      <span className={`font-mono text-[10px] uppercase tracking-wider ${
                        job.status === "shortlisted" ? "text-emerald-400" :
                        job.status === "applied" ? "text-cy" :
                        job.status === "ignored" ? "text-ink-200" : "text-ink-100"
                      }`}>{job.status}</span>
                      {!!job.maybe_applied && (
                        <span className="ml-1 text-[9px] text-amber-400 font-mono" title="Maybe Applied">MA</span>
                      )}
                    </td>
                    <td className="py-3">
                      <div className="flex gap-2" onClick={(e) => e.stopPropagation()}>
                        <button
                          onClick={() => updateStatus.mutate({ id: job.id, status: "shortlisted" })}
                          className="text-xs text-emerald-400 hover:text-emerald-300 font-mono transition-colors"
                          title="Shortlist"
                        >
                          ★
                        </button>
                        <button
                          onClick={() => updateStatus.mutate({ id: job.id, status: "ignored" })}
                          className="text-xs text-ink-200 hover:text-red-400 font-mono transition-colors"
                          title="Ignore"
                        >
                          ✕
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {selectedJobId && (
        <JobDetail
          jobId={selectedJobId}
          onClose={() => setSelectedJobId(null)}
        />
      )}

      {showRules && (
        <div className="w-96 border-l border-cy-border pl-6 overflow-y-auto">
          <ScoringRules />
        </div>
      )}

      {showConfig && (
        <div className="w-[420px] border-l border-cy-border pl-6 overflow-y-auto">
          <SearchConfig />
        </div>
      )}
    </div>
  );
}
