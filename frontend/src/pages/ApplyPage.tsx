import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPost } from "../api/client";

interface Document {
  id: number;
  doc_type: string;
  latex_source: string;
  user_edits: string | null;
  version: number;
  created_at: string;
}

interface Application {
  id: number;
  job_id: number;
  status: string;
  created_at: string;
  documents?: Document[];
}

export default function ApplyPage() {
  const qc = useQueryClient();
  const [selectedApp, setSelectedApp] = useState<number | null>(null);
  const [editingDoc, setEditingDoc] = useState<{ id: number; type: string; source: string } | null>(null);

  const { data: applications = [] } = useQuery<Application[]>({
    queryKey: ["applications"],
    queryFn: () => apiFetch("/apply/applications"),
  });

  const { data: appDetail } = useQuery<Application & { documents: Document[] }>({
    queryKey: ["application", selectedApp],
    queryFn: () => apiFetch(`/apply/applications/${selectedApp}`),
    enabled: !!selectedApp,
  });

  const generateDoc = useMutation({
    mutationFn: ({ appId, docType }: { appId: number; docType: string }) =>
      apiPost(`/apply/applications/${appId}/generate/${docType}`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["application", selectedApp] });
    },
  });

  const saveDoc = useMutation({
    mutationFn: ({ appId, docType, source }: { appId: number; docType: string; source: string }) =>
      apiPost(`/apply/applications/${appId}/documents`, {
        doc_type: docType,
        latex_source: source,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["application", selectedApp] });
      setEditingDoc(null);
    },
  });

  const latestDoc = (type: string) =>
    appDetail?.documents?.filter((d) => d.doc_type === type).sort((a, b) => b.version - a.version)[0];

  const resumeDoc = latestDoc("resume");
  const coverDoc = latestDoc("cover_letter");

  return (
    <div className="flex h-full">
      <div className="w-72 border-r border-cy-border p-4 overflow-y-auto">
        <h2 className="section-label mb-4">Applications</h2>
        {applications.length === 0 ? (
          <p className="text-ink-200 text-sm font-mono">
            No applications yet. Go to Scanner → click a job → Apply.
          </p>
        ) : (
          <div className="space-y-1">
            {applications.map((app) => (
              <button
                key={app.id}
                onClick={() => setSelectedApp(app.id)}
                className={`w-full text-left p-3 rounded-sm text-sm transition-colors duration-150 ${
                  selectedApp === app.id
                    ? "bg-cy-dim border border-cy-active text-cy"
                    : "border border-transparent text-ink-50 hover:bg-cy-dim"
                }`}
              >
                <div className="font-display font-medium">Application #{app.id}</div>
                <div className="text-xs font-mono text-ink-100 mt-0.5">
                  Job #{app.job_id} · <span className="uppercase tracking-wider">{app.status}</span>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="flex-1 p-6 overflow-y-auto">
        {!selectedApp ? (
          <div className="text-ink-200 text-center mt-20 font-mono text-sm">
            Select an application from the list
          </div>
        ) : !appDetail ? (
          <div className="text-ink-200 text-center mt-20 font-mono text-sm">Loading...</div>
        ) : (
          <div>
            <div className="flex items-center justify-between mb-6">
              <h2 className="text-xl font-display font-bold text-ink-50">
                Application #{appDetail.id}
              </h2>
              <span className="px-3 py-1 font-mono text-xs uppercase tracking-wider text-ink-100 border border-cy-border rounded-sm">
                {appDetail.status}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-6">
              {/* Resume */}
              <div className="card p-4">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="section-label">Resume</h3>
                  <div className="flex gap-2">
                    <button
                      onClick={() => generateDoc.mutate({ appId: appDetail.id, docType: "resume" })}
                      disabled={generateDoc.isPending}
                      className="btn-primary text-xs"
                    >
                      {generateDoc.isPending ? "Generating..." : resumeDoc ? "Regenerate" : "Generate"}
                    </button>
                    {resumeDoc && (
                      <button
                        onClick={() => setEditingDoc({ id: resumeDoc.id, type: "resume", source: resumeDoc.latex_source })}
                        className="btn-ghost text-xs"
                      >
                        Edit
                      </button>
                    )}
                    {resumeDoc && (
                      <a
                        href={`/api/apply/applications/${appDetail.id}/export/${resumeDoc.id}`}
                        className="btn-ghost text-xs inline-flex items-center"
                      >
                        PDF
                      </a>
                    )}
                  </div>
                </div>
                {resumeDoc ? (
                  <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-96 overflow-auto whitespace-pre-wrap font-mono leading-relaxed">
                    {resumeDoc.latex_source}
                  </pre>
                ) : (
                  <p className="text-ink-200 text-sm font-mono">
                    Click Generate to create a tailored resume.
                  </p>
                )}
              </div>

              {/* Cover Letter */}
              <div className="card p-4">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="section-label">Cover Letter</h3>
                  <div className="flex gap-2">
                    <button
                      onClick={() => generateDoc.mutate({ appId: appDetail.id, docType: "cover_letter" })}
                      disabled={generateDoc.isPending}
                      className="btn-primary text-xs"
                    >
                      {generateDoc.isPending ? "Generating..." : coverDoc ? "Regenerate" : "Generate"}
                    </button>
                    {coverDoc && (
                      <button
                        onClick={() => setEditingDoc({ id: coverDoc.id, type: "cover_letter", source: coverDoc.latex_source })}
                        className="btn-ghost text-xs"
                      >
                        Edit
                      </button>
                    )}
                    {coverDoc && (
                      <a
                        href={`/api/apply/applications/${appDetail.id}/export/${coverDoc.id}`}
                        className="btn-ghost text-xs inline-flex items-center"
                      >
                        PDF
                      </a>
                    )}
                  </div>
                </div>
                {coverDoc ? (
                  <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-96 overflow-auto whitespace-pre-wrap font-mono leading-relaxed">
                    {coverDoc.latex_source}
                  </pre>
                ) : (
                  <p className="text-ink-200 text-sm font-mono">
                    Click Generate to create a tailored cover letter.
                  </p>
                )}
              </div>
            </div>

            {editingDoc && (
              <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50">
                <div className="bg-ink-500 border border-cy-border rounded-sm p-6 w-3/4 max-h-[80vh] flex flex-col">
                  <h3 className="text-base font-display font-bold text-ink-50 mb-4">
                    Edit {editingDoc.type === "resume" ? "Resume" : "Cover Letter"}
                  </h3>
                  <textarea
                    value={editingDoc.source}
                    onChange={(e) => setEditingDoc({ ...editingDoc, source: e.target.value })}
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
    </div>
  );
}
