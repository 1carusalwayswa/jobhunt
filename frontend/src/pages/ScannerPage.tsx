import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPut, apiPost } from "../api/client";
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
  const [showScanForm, setShowScanForm] = useState(false);
  const [scanForm, setScanForm] = useState({ title: "", company: "", location: "", jd_text: "" });

  const { data: jobsData, isLoading } = useQuery<{ jobs: Job[]; total: number }>({
    queryKey: ["jobs", statusFilter],
    queryFn: () => apiFetch(`/jobs${statusFilter !== "all" ? `?status=${statusFilter}` : ""}`),
  });

  const { data: scanStatus } = useQuery<ScannerStatus>({
    queryKey: ["scanner-status"],
    queryFn: () => apiFetch("/scanner/status"),
  });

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

  const jobs = jobsData?.jobs ?? [];

  return (
    <div className="flex gap-6 h-full">
      <div className="flex-1 space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-xl font-bold">Scanner</h1>
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-2 text-sm text-slate-400">
              <input
                type="checkbox"
                checked={scanStatus?.enabled ?? false}
                onChange={(e) => toggleAutoScan.mutate(e.target.checked)}
                className="rounded"
              />
              Auto-scan
            </label>
            <button
              onClick={() => setShowRules(!showRules)}
              className={`px-3 py-1.5 rounded-lg text-sm font-medium ${
                showRules ? "bg-slate-600 text-white" : "border border-slate-600 text-slate-400 hover:text-slate-200"
              }`}
            >
              Rules
            </button>
            <button
              onClick={() => setShowScanForm(!showScanForm)}
              className="px-3 py-1.5 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-500"
            >
              + Add Job
            </button>
          </div>
        </div>

        {showScanForm && (
          <div className="p-4 bg-slate-800 rounded-lg space-y-3 border border-slate-700">
            <div className="grid grid-cols-3 gap-3">
              <input
                placeholder="Job Title"
                value={scanForm.title}
                onChange={(e) => setScanForm({ ...scanForm, title: e.target.value })}
                className="px-3 py-2 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200"
              />
              <input
                placeholder="Company"
                value={scanForm.company}
                onChange={(e) => setScanForm({ ...scanForm, company: e.target.value })}
                className="px-3 py-2 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200"
              />
              <input
                placeholder="Location"
                value={scanForm.location}
                onChange={(e) => setScanForm({ ...scanForm, location: e.target.value })}
                className="px-3 py-2 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200"
              />
            </div>
            <textarea
              placeholder="Paste job description here..."
              value={scanForm.jd_text}
              onChange={(e) => setScanForm({ ...scanForm, jd_text: e.target.value })}
              rows={6}
              className="w-full px-3 py-2 bg-slate-900 border border-slate-600 rounded text-sm text-slate-200"
            />
            <button
              onClick={() => scan.mutate(scanForm)}
              disabled={!scanForm.title || !scanForm.jd_text || scan.isPending}
              className="px-4 py-2 bg-green-600 text-white rounded-lg text-sm font-medium hover:bg-green-500 disabled:opacity-50"
            >
              {scan.isPending ? "Scanning..." : "Scan & Score"}
            </button>
          </div>
        )}

        <div className="flex gap-2">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab}
              onClick={() => setStatusFilter(tab)}
              className={`px-3 py-1 rounded text-sm capitalize ${
                statusFilter === tab
                  ? "bg-blue-600 text-white"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>

        {isLoading ? (
          <div className="text-slate-400">Loading...</div>
        ) : jobs.length === 0 ? (
          <div className="text-slate-500 text-center py-12">
            No jobs found. Click "+ Add Job" to scan a job description.
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-slate-400 border-b border-slate-700">
                <th className="pb-2 font-medium">Score</th>
                <th className="pb-2 font-medium">Title</th>
                <th className="pb-2 font-medium">Company</th>
                <th className="pb-2 font-medium">Status</th>
                <th className="pb-2 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => {
                const score = job.latest_score?.score ?? 0;
                const gated = !!job.latest_score?.gated_by;
                return (
                  <tr
                    key={job.id}
                    onClick={() => setSelectedJobId(job.id)}
                    className={`border-b border-slate-800 cursor-pointer hover:bg-slate-800/50 ${
                      selectedJobId === job.id ? "bg-slate-800" : ""
                    }`}
                  >
                    <td className="py-2">
                      <span
                        className={`inline-block w-10 text-center rounded text-xs font-bold py-0.5 ${
                          gated
                            ? "bg-red-900/50 text-red-400"
                            : score >= 70
                            ? "bg-green-900/50 text-green-400"
                            : score >= 40
                            ? "bg-yellow-900/50 text-yellow-400"
                            : "bg-slate-700 text-slate-400"
                        }`}
                      >
                        {gated ? "G" : score}
                      </span>
                    </td>
                    <td className="py-2 text-slate-200">{job.title}</td>
                    <td className="py-2 text-slate-400">{job.company}</td>
                    <td className="py-2">
                      <span
                        className={`text-xs px-2 py-0.5 rounded capitalize ${
                          job.status === "shortlisted"
                            ? "bg-green-900/30 text-green-400"
                            : job.status === "ignored"
                            ? "bg-slate-700 text-slate-500"
                            : job.status === "applied"
                            ? "bg-blue-900/30 text-blue-400"
                            : "bg-slate-700 text-slate-300"
                        }`}
                      >
                        {job.status}
                      </span>
                    </td>
                    <td className="py-2">
                      <div className="flex gap-1" onClick={(e) => e.stopPropagation()}>
                        <button
                          onClick={() => updateStatus.mutate({ id: job.id, status: "shortlisted" })}
                          className="text-xs px-2 py-0.5 text-green-400 hover:bg-green-900/30 rounded"
                          title="Shortlist"
                        >
                          ★
                        </button>
                        <button
                          onClick={() => updateStatus.mutate({ id: job.id, status: "ignored" })}
                          className="text-xs px-2 py-0.5 text-slate-500 hover:bg-slate-700 rounded"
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
        <div className="w-96 border-l border-slate-700 pl-6 overflow-y-auto">
          <ScoringRules />
        </div>
      )}
    </div>
  );
}
