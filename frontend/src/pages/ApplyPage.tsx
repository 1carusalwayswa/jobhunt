import { useState } from "react";
import { useLocation } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPost, apiPut, apiDelete } from "../api/client";
import { apiStream } from "../api/sse";
import LessonsPanel from "../components/LessonsPanel";
import StrategyEditor, { Strategy } from "../components/StrategyEditor";
import StrategyPreview from "../components/StrategyPreview";
import HrReviewPanel, { HRReview } from "../components/HrReviewPanel";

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

interface JobInfo {
  id: number;
  title: string;
  company: string;
  location: string;
  jd_text: string;
  latest_score: {
    score: number;
    rationale: string;
    matched_skills: string;
    gated_by: string | null;
  } | null;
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

export default function ApplyPage() {
  const qc = useQueryClient();
  const location = useLocation();
  const [selectedApp, setSelectedApp] = useState<number | null>(
    (location.state as { appId?: number } | null)?.appId ?? null
  );
  const [showLessons, setShowLessons] = useState(false);
  const [editingStrategy, setEditingStrategy] = useState(false);
  const [showRecap, setShowRecap] = useState(false);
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

  const { data: jobInfo } = useQuery<JobInfo>({
    queryKey: ["job", appDetail?.job_id],
    queryFn: () => apiFetch(`/jobs/${appDetail!.job_id}`),
    enabled: !!appDetail,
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
      setEditingStrategy(false);
      qc.invalidateQueries({ queryKey: ["application", selectedApp] });
    },
  });

  const [streaming, setStreaming] = useState<Record<string, string | null>>({});
  const [reviewing, setReviewing] = useState<Record<string, boolean>>({});
  const [genError, setGenError] = useState<Record<string, string | null>>({});

  const generateStreaming = async (docType: string) => {
    if (!appDetail) return;
    const key = `${appDetail.id}:${docType}`;
    setGenError((p) => ({ ...p, [key]: null }));
    setStreaming((p) => ({ ...p, [key]: "" }));
    try {
      await apiStream(
        `/apply/applications/${appDetail.id}/generate/${docType}`,
        { stream: true },
        {
          onDelta: (t) =>
            setStreaming((p) => ({ ...p, [key]: (p[key] ?? "") + t })),
          onDone: async (data) => {
            const d = data as { document: Document };
            setStreaming((p) => ({ ...p, [key]: null }));
            await qc.invalidateQueries({ queryKey: ["application", selectedApp] });
            // HR Gate auto-trigger
            setReviewing((p) => ({ ...p, [key]: true }));
            try {
              await apiPost(
                `/apply/applications/${appDetail.id}/hr-review/${d.document.id}`,
                {}
              );
            } catch {
              setGenError((p) => ({
                ...p,
                [key]: "HR review failed — click HR Gate to retry",
              }));
            }
            setReviewing((p) => ({ ...p, [key]: false }));
            qc.invalidateQueries({ queryKey: ["application", selectedApp] });
          },
          onError: (msg) => {
            setStreaming((p) => ({ ...p, [key]: null }));
            setGenError((p) => ({ ...p, [key]: msg }));
          },
        }
      );
    } catch {
      setStreaming((p) => ({ ...p, [key]: null }));
      setGenError((p) => ({ ...p, [key]: "Generation failed" }));
    }
  };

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

  const deleteApp = useMutation({
    mutationFn: (appId: number) => apiDelete(`/apply/applications/${appId}`),
    onSuccess: (_data, appId) => {
      qc.invalidateQueries({ queryKey: ["applications"] });
      if (selectedApp === appId) setSelectedApp(null);
    },
  });

  const handleSelectApp = (id: number) => {
    generateStrategy.reset();
    saveStrategy.reset();
    setEditingStrategy(false);
    setShowRecap(false);
    setSelectedApp(id);
  };

  const jobMatchedSkills: string[] = (() => {
    const raw = jobInfo?.latest_score?.matched_skills;
    if (!raw) return [];
    try {
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  })();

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
              <div
                key={app.id}
                onClick={() => handleSelectApp(app.id)}
                className={`group relative w-full text-left p-3 rounded-sm text-sm cursor-pointer transition-colors duration-150 ${
                  selectedApp === app.id
                    ? "bg-cy-dim border border-cy-active text-cy"
                    : "border border-transparent text-ink-50 hover:bg-cy-dim"
                }`}
              >
                <div className="font-display font-medium pr-5">
                  {app.job_title ?? `Application #${app.id}`}
                </div>
                <div className="text-xs font-mono text-ink-100 mt-0.5">
                  {app.job_company ?? `Job #${app.job_id}`} ·{" "}
                  <span className="uppercase tracking-wider">{app.status}</span>
                </div>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    if (confirm(`Delete application "${app.job_title ?? `#${app.id}`}" and its documents?`)) {
                      deleteApp.mutate(app.id);
                    }
                  }}
                  disabled={deleteApp.isPending}
                  className="absolute top-2 right-2 text-ink-200 hover:text-red-400 text-xs opacity-0 group-hover:opacity-100 transition-opacity"
                  title="Delete application"
                >
                  ✕
                </button>
              </div>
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
              <div className="space-y-4">
                {generateStrategy.isPending ? (
                  <div className="card p-6 space-y-3">
                    <h3 className="section-label">Strategy Preview</h3>
                    <div className="text-sm text-ink-100 font-mono animate-pulse">
                      Analyzing job & profile...
                    </div>
                  </div>
                ) : generateStrategy.isSuccess && parsedStrategy ? (
                  editingStrategy ? (
                    <div className="card p-6 space-y-4">
                      <div className="flex items-center justify-between">
                        <h3 className="section-label">Adjust Strategy</h3>
                        <button
                          onClick={() => setEditingStrategy(false)}
                          className="btn-ghost text-xs"
                        >
                          Back to Preview
                        </button>
                      </div>
                      <StrategyEditor
                        strategy={parsedStrategy}
                        confirming={saveStrategy.isPending}
                        onConfirm={(edited) =>
                          saveStrategy.mutate({ appId: appDetail.id, strategy: edited })
                        }
                      />
                    </div>
                  ) : (
                    <>
                      <StrategyPreview strategy={parsedStrategy} />
                      <div className="flex gap-3">
                        <button
                          onClick={() =>
                            saveStrategy.mutate({
                              appId: appDetail.id,
                              strategy: parsedStrategy,
                            })
                          }
                          disabled={saveStrategy.isPending}
                          className="btn-primary"
                        >
                          {saveStrategy.isPending ? "Saving..." : "Confirm & Generate"}
                        </button>
                        <button
                          onClick={() => setEditingStrategy(true)}
                          className="btn-ghost text-xs"
                        >
                          Adjust Details
                        </button>
                      </div>
                    </>
                  )
                ) : (
                  <div className="card p-6 space-y-4">
                    <h3 className="section-label">Job Snapshot</h3>
                    {jobInfo ? (
                      <div className="space-y-3">
                        <div>
                          <div className="font-display font-medium text-ink-50">
                            {jobInfo.title}
                          </div>
                          <div className="text-xs font-mono text-ink-100 mt-0.5">
                            {jobInfo.company}
                            {jobInfo.location ? ` · ${jobInfo.location}` : ""}
                          </div>
                        </div>
                        {jobInfo.latest_score && !jobInfo.latest_score.gated_by && (
                          <p className="text-sm text-ink-100">
                            <span className="text-cy font-mono">
                              {jobInfo.latest_score.score}/100
                            </span>{" "}
                            {jobInfo.latest_score.rationale}
                          </p>
                        )}
                        {jobMatchedSkills.length > 0 && (
                          <div className="flex flex-wrap gap-1">
                            {jobMatchedSkills.map((s) => (
                              <span
                                key={s}
                                className="px-2 py-0.5 border border-cy-border text-cy text-[11px] font-mono rounded-sm"
                              >
                                {s}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    ) : (
                      <div className="text-sm text-ink-100 font-mono">
                        Loading job info...
                      </div>
                    )}
                    <p className="text-sm text-ink-100">
                      Next: analyze this JD against your profile — job overview,
                      hook points, and a generation plan for your confirmation.
                    </p>
                    <button
                      onClick={() => generateStrategy.mutate(appDetail.id)}
                      className="btn-primary"
                    >
                      Prepare Strategy
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* Strategy recap (steps 2-3) */}
            {step !== "strategy" && parsedStrategy && (
              <div>
                <button
                  onClick={() => setShowRecap(!showRecap)}
                  className="text-xs font-mono text-ink-200 hover:text-ink-50 transition-colors"
                >
                  {showRecap ? "▾" : "▸"} Strategy & JD summary
                </button>
                {showRecap && (
                  <div className="mt-3">
                    <StrategyPreview strategy={parsedStrategy} />
                  </div>
                )}
              </div>
            )}

            {/* Step 2: Generate + HR Review */}
            {step === "generate" && (
              <div className="grid grid-cols-2 gap-6">
                {[
                  { label: "Resume", doc: resumeDoc, type: "resume" },
                  { label: "Cover Letter", doc: coverDoc, type: "cover_letter" },
                ].map(({ label, doc, type }) => {
                  const key = `${appDetail.id}:${type}`;
                  const review = parseHRReview(doc);
                  const live = streaming[key];
                  const isStreaming = live != null;
                  return (
                    <div key={type} className="card p-4 space-y-3">
                      <div className="flex items-center justify-between">
                        <h3 className="section-label">{label}</h3>
                        <div className="flex gap-2">
                          <button
                            onClick={() => generateStreaming(type)}
                            disabled={isStreaming || !!reviewing[key]}
                            className="btn-primary text-xs"
                          >
                            {isStreaming
                              ? "Generating..."
                              : reviewing[key]
                                ? "Reviewing..."
                                : doc
                                  ? "Regenerate"
                                  : "Generate"}
                          </button>
                          {doc && !isStreaming && (
                            <>
                              <button
                                onClick={() =>
                                  runHRReview.mutate({
                                    appId: appDetail.id,
                                    docId: doc.id,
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
                                    id: doc.id,
                                    type,
                                    source: doc.latex_source,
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
                      {genError[key] && (
                        <p className="text-xs text-red-400 font-mono">
                          {genError[key]}
                        </p>
                      )}
                      {isStreaming ? (
                        <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-72 overflow-auto whitespace-pre-wrap font-mono leading-relaxed animate-pulse">
                          {live}
                        </pre>
                      ) : doc ? (
                        <>
                          {review && (
                            <HrReviewPanel
                              review={review}
                              onSaveLesson={(rule) => saveLesson.mutate(rule)}
                            />
                          )}
                          <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-72 overflow-auto whitespace-pre-wrap font-mono leading-relaxed">
                            {doc.latex_source}
                          </pre>
                        </>
                      ) : (
                        <p className="text-ink-200 text-sm font-mono">
                          Click Generate to create a tailored {label.toLowerCase()}.
                        </p>
                      )}
                    </div>
                  );
                })}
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
                              onClick={() => generateStreaming(type)}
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
                          return (
                            <HrReviewPanel
                              review={review}
                              onSaveLesson={(rule) => saveLesson.mutate(rule)}
                            />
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
