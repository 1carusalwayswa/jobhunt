import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPost, apiPut } from "../api/client";
import LessonsPanel from "../components/LessonsPanel";

interface Document {
  id: number;
  doc_type: string;
  latex_source: string;
  user_edits: string | null;
  hr_review: string | null;
  version: number;
  created_at: string;
}

interface Application {
  id: number;
  job_id: number;
  job_title?: string;
  job_company?: string;
  status: string;
  strategy?: string | null;
  created_at: string;
  documents?: Document[];
}

interface Strategy {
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

interface HRReview {
  verdict: "green" | "yellow" | "red";
  issues: Array<{
    severity: string;
    category: string;
    description: string;
    suggestion: string;
  }>;
}

type FlowStep = "strategy" | "generate" | "export";

function deriveStep(app: Application & { documents?: Document[] }): FlowStep {
  const hasStrategy = app.strategy != null;
  const docs = app.documents ?? [];
  const hasDocs = docs.length > 0;
  if (!hasStrategy) return "strategy";
  if (!hasDocs) return "generate";
  return "export";
}

const VERDICT_BADGE: Record<string, { label: string; color: string }> = {
  green: { label: "PASS", color: "text-emerald-400 border-emerald-400" },
  yellow: { label: "REVIEW", color: "text-amber-400 border-amber-400" },
  red: { label: "ISSUES", color: "text-red-400 border-red-400" },
};

export default function ApplyPage() {
  const qc = useQueryClient();
  const [selectedApp, setSelectedApp] = useState<number | null>(null);
  const [showLessons, setShowLessons] = useState(false);
  const [editingDoc, setEditingDoc] = useState<{
    id: number;
    type: string;
    source: string;
  } | null>(null);

  const { data: applications = [] } = useQuery<Application[]>({
    queryKey: ["applications"],
    queryFn: () => apiFetch("/apply/applications"),
  });

  const { data: appDetail } = useQuery<
    Application & { documents: Document[] }
  >({
    queryKey: ["application", selectedApp],
    queryFn: () => apiFetch(`/apply/applications/${selectedApp}`),
    enabled: !!selectedApp,
  });

  const generateStrategy = useMutation({
    mutationFn: (appId: number) =>
      apiPost<Strategy>(`/apply/applications/${appId}/strategy`, {}),
  });

  const saveStrategy = useMutation({
    mutationFn: ({ appId, strategy }: { appId: number; strategy: Strategy }) =>
      apiPut(`/apply/applications/${appId}/strategy`, strategy),
    onSuccess: () => {
      generateStrategy.reset();
      qc.invalidateQueries({ queryKey: ["application", selectedApp] });
    },
  });

  const generateDoc = useMutation({
    mutationFn: ({ appId, docType }: { appId: number; docType: string }) =>
      apiPost(`/apply/applications/${appId}/generate/${docType}`, {}),
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ["application", selectedApp] }),
  });

  const runHRReview = useMutation({
    mutationFn: ({ appId, docId }: { appId: number; docId: number }) =>
      apiPost<HRReview>(`/apply/applications/${appId}/hr-review/${docId}`, {}),
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ["application", selectedApp] }),
  });

  const updateStatus = useMutation({
    mutationFn: ({ appId, status }: { appId: number; status: string }) =>
      apiPut(`/apply/applications/${appId}/status`, { status }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["applications"] });
      qc.invalidateQueries({ queryKey: ["application", selectedApp] });
    },
  });

  const saveDoc = useMutation({
    mutationFn: ({
      appId,
      docType,
      source,
    }: {
      appId: number;
      docType: string;
      source: string;
    }) =>
      apiPost(`/apply/applications/${appId}/documents`, {
        doc_type: docType,
        latex_source: source,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["application", selectedApp] });
      setEditingDoc(null);
    },
  });

  const saveLesson = useMutation({
    mutationFn: (rule: string) =>
      apiPost("/lessons", { scope: "apply", rule, source: "hr_gate" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["lessons"] }),
  });

  const handleSelectApp = (id: number) => {
    generateStrategy.reset();
    saveStrategy.reset();
    setSelectedApp(id);
  };

  const latestDoc = (type: string) =>
    appDetail?.documents
      ?.filter((d) => d.doc_type === type)
      .sort((a, b) => b.version - a.version)[0];

  const parsedStrategy: Strategy | null = (() => {
    if (generateStrategy.data) return generateStrategy.data;
    if (!appDetail?.strategy) return null;
    try {
      return typeof appDetail.strategy === "string"
        ? JSON.parse(appDetail.strategy)
        : appDetail.strategy;
    } catch {
      return null;
    }
  })();

  const showingStrategyPreview = generateStrategy.isSuccess && !saveStrategy.isSuccess;
  const step: FlowStep = showingStrategyPreview
    ? "strategy"
    : appDetail
      ? deriveStep(appDetail)
      : "strategy";
  const resumeDoc = latestDoc("resume");
  const coverDoc = latestDoc("cover_letter");

  const parseHRReview = (doc: Document | undefined): HRReview | null => {
    if (!doc?.hr_review) return null;
    try {
      return JSON.parse(doc.hr_review);
    } catch {
      return null;
    }
  };

  return (
    <div className="flex h-full">
      {/* App List Sidebar */}
      <div className="w-72 border-r border-cy-border p-4 overflow-y-auto shrink-0">
        <h2 className="section-label mb-4">Applications</h2>
        {applications.length === 0 ? (
          <p className="text-ink-200 text-sm font-mono">
            No applications yet. Go to Scanner, pick a job, click Apply.
          </p>
        ) : (
          <div className="space-y-1">
            {applications.map((app) => (
              <button
                key={app.id}
                onClick={() => handleSelectApp(app.id)}
                className={`w-full text-left p-3 rounded-sm text-sm transition-colors duration-150 ${
                  selectedApp === app.id
                    ? "bg-cy-dim border border-cy-active text-cy"
                    : "border border-transparent text-ink-50 hover:bg-cy-dim"
                }`}
              >
                <div className="font-display font-medium">
                  {app.job_title ?? `Application #${app.id}`}
                </div>
                <div className="text-xs font-mono text-ink-100 mt-0.5">
                  {app.job_company ?? `Job #${app.job_id}`} ·{" "}
                  <span className="uppercase tracking-wider">{app.status}</span>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Main Content */}
      <div className="flex-1 p-6 overflow-y-auto">
        {!selectedApp ? (
          <div className="text-ink-200 text-center mt-20 font-mono text-sm">
            Select an application from the list
          </div>
        ) : !appDetail ? (
          <div className="text-ink-200 text-center mt-20 font-mono text-sm">
            Loading...
          </div>
        ) : (
          <div className="space-y-6">
            {/* Header */}
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-xl font-display font-bold text-ink-50">
                  {appDetail.job_title ?? `Application #${appDetail.id}`}
                </h2>
                <span className="text-xs font-mono text-ink-200">
                  {appDetail.job_company}
                </span>
              </div>
              <div className="flex items-center gap-3">
                <select
                  value={appDetail.status}
                  onChange={(e) =>
                    updateStatus.mutate({
                      appId: appDetail.id,
                      status: e.target.value,
                    })
                  }
                  className="px-3 py-1 font-mono text-xs uppercase tracking-wider text-ink-100 border border-cy-border rounded-sm bg-transparent cursor-pointer hover:border-cy-active focus:border-cy-active focus:outline-none transition-colors"
                >
                  {["draft", "submitted", "interview", "offered", "rejected"].map(
                    (s) => (
                      <option
                        key={s}
                        value={s}
                        className="bg-ink-500 normal-case tracking-normal"
                      >
                        {s}
                      </option>
                    )
                  )}
                </select>
                <button
                  onClick={() => setShowLessons(!showLessons)}
                  className={`btn-ghost text-xs ${showLessons ? "border-cy-active text-cy" : ""}`}
                >
                  Rules
                </button>
              </div>
            </div>

            {/* Step indicators */}
            <div className="flex gap-1">
              {(["strategy", "generate", "export"] as FlowStep[]).map((s) => (
                <div
                  key={s}
                  className={`flex-1 h-1 rounded-sm ${
                    s === step
                      ? "bg-cy"
                      : (s === "strategy" && step !== "strategy") ||
                          (s === "generate" && step === "export")
                        ? "bg-cy/30"
                        : "bg-ink-300"
                  }`}
                />
              ))}
            </div>

            {/* Step 1: Strategy */}
            {step === "strategy" && (
              <div className="card p-6 space-y-4">
                <h3 className="section-label">Strategy Preview</h3>
                <p className="text-sm text-ink-100">
                  Before generating documents, the LLM will analyze the job and
                  your profile to plan its approach.
                </p>
                {generateStrategy.isPending ? (
                  <div className="text-sm text-ink-100 font-mono animate-pulse">
                    Analyzing...
                  </div>
                ) : generateStrategy.isSuccess && parsedStrategy ? (
                  <div className="space-y-4">
                    <div>
                      <h4 className="text-xs font-mono text-ink-200 uppercase tracking-wider mb-2">
                        Resume Strategy
                      </h4>
                      <div className="space-y-2 text-sm">
                        <p>
                          <span className="text-ink-200">Positioning:</span>{" "}
                          <span className="text-ink-50">
                            {parsedStrategy.resume_strategy.positioning}
                          </span>
                        </p>
                        <p>
                          <span className="text-ink-200">
                            Skills to emphasize:
                          </span>{" "}
                          {parsedStrategy.resume_strategy.skills_to_emphasize.map(
                            (s) => (
                              <span
                                key={s}
                                className="inline-block px-2 py-0.5 border border-cy-border text-cy text-[11px] font-mono rounded-sm mr-1"
                              >
                                {s}
                              </span>
                            )
                          )}
                        </p>
                        {parsedStrategy.resume_strategy.gaps_to_address.length >
                          0 && (
                          <p>
                            <span className="text-ink-200">Gaps:</span>{" "}
                            <span className="text-amber-400 text-xs">
                              {parsedStrategy.resume_strategy.gaps_to_address.join(
                                ", "
                              )}
                            </span>
                          </p>
                        )}
                      </div>
                    </div>
                    <div>
                      <h4 className="text-xs font-mono text-ink-200 uppercase tracking-wider mb-2">
                        Cover Letter Strategy
                      </h4>
                      <div className="space-y-2 text-sm">
                        <p>
                          <span className="text-ink-200">Opening hook:</span>{" "}
                          <span className="text-ink-50">
                            {
                              parsedStrategy.cover_letter_strategy
                                .opening_hook
                            }
                          </span>
                        </p>
                        <p>
                          <span className="text-ink-200">Selling points:</span>{" "}
                          {parsedStrategy.cover_letter_strategy.selling_points.map(
                            (p, i) => (
                              <span key={i} className="text-ink-50">
                                {i > 0 ? ", " : ""}
                                {p}
                              </span>
                            )
                          )}
                        </p>
                      </div>
                    </div>
                    <button
                      onClick={() =>
                        saveStrategy.mutate({
                          appId: appDetail.id,
                          strategy: parsedStrategy,
                        })
                      }
                      className="btn-primary"
                    >
                      Confirm & Generate
                    </button>
                  </div>
                ) : (
                  <button
                    onClick={() => generateStrategy.mutate(appDetail.id)}
                    className="btn-primary"
                  >
                    Prepare Strategy
                  </button>
                )}
              </div>
            )}

            {/* Step 2: Generate + HR Review */}
            {step === "generate" && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-6">
                  {/* Resume */}
                  <div className="card p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="section-label">Resume</h3>
                      <div className="flex gap-2">
                        <button
                          onClick={() =>
                            generateDoc.mutate({
                              appId: appDetail.id,
                              docType: "resume",
                            })
                          }
                          disabled={generateDoc.isPending}
                          className="btn-primary text-xs"
                        >
                          {generateDoc.isPending
                            ? "Generating..."
                            : resumeDoc
                              ? "Regenerate"
                              : "Generate"}
                        </button>
                        {resumeDoc && (
                          <>
                            <button
                              onClick={() =>
                                runHRReview.mutate({
                                  appId: appDetail.id,
                                  docId: resumeDoc.id,
                                })
                              }
                              disabled={runHRReview.isPending}
                              className="btn-ghost text-xs"
                            >
                              {runHRReview.isPending ? "Reviewing..." : "HR Gate"}
                            </button>
                            <button
                              onClick={() =>
                                setEditingDoc({
                                  id: resumeDoc.id,
                                  type: "resume",
                                  source: resumeDoc.latex_source,
                                })
                              }
                              className="btn-ghost text-xs"
                            >
                              Edit
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                    {resumeDoc ? (
                      <>
                        {(() => {
                          const review = parseHRReview(resumeDoc);
                          if (!review) return null;
                          const badge = VERDICT_BADGE[review.verdict];
                          return (
                            <div className="space-y-2">
                              <span
                                className={`inline-block px-2 py-0.5 border rounded-sm text-[11px] font-mono font-bold ${badge.color}`}
                              >
                                {badge.label}
                              </span>
                              {review.issues.map((issue, i) => (
                                <div
                                  key={i}
                                  className="text-xs p-2 bg-ink-400 rounded-sm"
                                >
                                  <span
                                    className={
                                      issue.severity === "red"
                                        ? "text-red-400"
                                        : "text-amber-400"
                                    }
                                  >
                                    [{issue.category}]
                                  </span>{" "}
                                  <span className="text-ink-100">
                                    {issue.description}
                                  </span>
                                  <p className="text-ink-200 mt-1">
                                    Fix: {issue.suggestion}
                                  </p>
                                  <button
                                    onClick={() => saveLesson.mutate(issue.description)}
                                    className="mt-1 text-[10px] font-mono text-ink-200 border border-ink-300 rounded-sm px-1.5 py-0.5 hover:border-cy-active hover:text-cy transition-colors"
                                  >
                                    Save as Lesson
                                  </button>
                                </div>
                              ))}
                            </div>
                          );
                        })()}
                        <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-72 overflow-auto whitespace-pre-wrap font-mono leading-relaxed">
                          {resumeDoc.latex_source}
                        </pre>
                      </>
                    ) : (
                      <p className="text-ink-200 text-sm font-mono">
                        Click Generate to create a tailored resume.
                      </p>
                    )}
                  </div>

                  {/* Cover Letter */}
                  <div className="card p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="section-label">Cover Letter</h3>
                      <div className="flex gap-2">
                        <button
                          onClick={() =>
                            generateDoc.mutate({
                              appId: appDetail.id,
                              docType: "cover_letter",
                            })
                          }
                          disabled={generateDoc.isPending}
                          className="btn-primary text-xs"
                        >
                          {generateDoc.isPending
                            ? "Generating..."
                            : coverDoc
                              ? "Regenerate"
                              : "Generate"}
                        </button>
                        {coverDoc && (
                          <>
                            <button
                              onClick={() =>
                                runHRReview.mutate({
                                  appId: appDetail.id,
                                  docId: coverDoc.id,
                                })
                              }
                              disabled={runHRReview.isPending}
                              className="btn-ghost text-xs"
                            >
                              {runHRReview.isPending ? "Reviewing..." : "HR Gate"}
                            </button>
                            <button
                              onClick={() =>
                                setEditingDoc({
                                  id: coverDoc.id,
                                  type: "cover_letter",
                                  source: coverDoc.latex_source,
                                })
                              }
                              className="btn-ghost text-xs"
                            >
                              Edit
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                    {coverDoc ? (
                      <>
                        {(() => {
                          const review = parseHRReview(coverDoc);
                          if (!review) return null;
                          const badge = VERDICT_BADGE[review.verdict];
                          return (
                            <div className="space-y-2">
                              <span
                                className={`inline-block px-2 py-0.5 border rounded-sm text-[11px] font-mono font-bold ${badge.color}`}
                              >
                                {badge.label}
                              </span>
                              {review.issues.map((issue, i) => (
                                <div
                                  key={i}
                                  className="text-xs p-2 bg-ink-400 rounded-sm"
                                >
                                  <span
                                    className={
                                      issue.severity === "red"
                                        ? "text-red-400"
                                        : "text-amber-400"
                                    }
                                  >
                                    [{issue.category}]
                                  </span>{" "}
                                  <span className="text-ink-100">
                                    {issue.description}
                                  </span>
                                  <p className="text-ink-200 mt-1">
                                    Fix: {issue.suggestion}
                                  </p>
                                  <button
                                    onClick={() => saveLesson.mutate(issue.description)}
                                    className="mt-1 text-[10px] font-mono text-ink-200 border border-ink-300 rounded-sm px-1.5 py-0.5 hover:border-cy-active hover:text-cy transition-colors"
                                  >
                                    Save as Lesson
                                  </button>
                                </div>
                              ))}
                            </div>
                          );
                        })()}
                        <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-72 overflow-auto whitespace-pre-wrap font-mono leading-relaxed">
                          {coverDoc.latex_source}
                        </pre>
                      </>
                    ) : (
                      <p className="text-ink-200 text-sm font-mono">
                        Click Generate to create a tailored cover letter.
                      </p>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Step 3: Export */}
            {step === "export" && (
              <div className="grid grid-cols-2 gap-6">
                {[
                  { label: "Resume", doc: resumeDoc, type: "resume" },
                  { label: "Cover Letter", doc: coverDoc, type: "cover_letter" },
                ].map(({ label, doc, type }) => (
                  <div key={type} className="card p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="section-label">{label}</h3>
                      <div className="flex gap-2">
                        {doc && (
                          <>
                            <a
                              href={`/api/apply/applications/${appDetail.id}/export/${doc.id}`}
                              className="btn-primary text-xs inline-flex items-center"
                            >
                              Export PDF
                            </a>
                            <button
                              onClick={() =>
                                setEditingDoc({
                                  id: doc.id,
                                  type,
                                  source: doc.latex_source,
                                })
                              }
                              className="btn-ghost text-xs"
                            >
                              Edit
                            </button>
                            <button
                              onClick={() =>
                                generateDoc.mutate({
                                  appId: appDetail.id,
                                  docType: type,
                                })
                              }
                              className="btn-ghost text-xs"
                            >
                              Regenerate
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                    {doc ? (
                      <>
                        {(() => {
                          const review = parseHRReview(doc);
                          if (!review) return null;
                          const badge = VERDICT_BADGE[review.verdict];
                          return (
                            <span
                              className={`inline-block px-2 py-0.5 border rounded-sm text-[11px] font-mono font-bold ${badge.color}`}
                            >
                              {badge.label}
                            </span>
                          );
                        })()}
                        <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-72 overflow-auto whitespace-pre-wrap font-mono leading-relaxed">
                          {doc.latex_source}
                        </pre>
                      </>
                    ) : (
                      <p className="text-ink-200 text-sm font-mono">
                        No document generated yet.
                      </p>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* LaTeX Editor Modal */}
            {editingDoc && (
              <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50">
                <div className="bg-ink-500 border border-cy-border rounded-sm p-6 w-3/4 max-h-[80vh] flex flex-col">
                  <h3 className="text-base font-display font-bold text-ink-50 mb-4">
                    Edit{" "}
                    {editingDoc.type === "resume" ? "Resume" : "Cover Letter"}
                  </h3>
                  <textarea
                    value={editingDoc.source}
                    onChange={(e) =>
                      setEditingDoc({ ...editingDoc, source: e.target.value })
                    }
                    className="flex-1 bg-ink-900 text-ink-50 p-4 rounded-sm font-mono text-sm resize-none min-h-[400px] border border-cy-border focus:border-cy-active focus:outline-none"
                  />
                  <div className="flex justify-end gap-3 mt-4">
                    <button
                      onClick={() => setEditingDoc(null)}
                      className="btn-ghost"
                    >
                      Cancel
                    </button>
                    <button
                      onClick={() =>
                        saveDoc.mutate({
                          appId: appDetail.id,
                          docType: editingDoc.type,
                          source: editingDoc.source,
                        })
                      }
                      disabled={saveDoc.isPending}
                      className="btn-primary"
                    >
                      {saveDoc.isPending ? "Saving..." : "Save"}
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Lessons Sidebar */}
      {showLessons && (
        <div className="w-80 border-l border-cy-border p-4 overflow-y-auto shrink-0">
          <LessonsPanel />
        </div>
      )}
    </div>
  );
}
