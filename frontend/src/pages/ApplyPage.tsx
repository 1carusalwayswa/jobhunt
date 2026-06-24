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
      {/* Application list */}
      <div className="w-72 border-r border-slate-700 p-4 overflow-y-auto">
        <h2 className="text-lg font-bold text-slate-200 mb-4">Applications</h2>
        {applications.length === 0 ? (
          <p className="text-slate-500 text-sm">
            No applications yet. Go to Scanner → click a job → Apply.
          </p>
        ) : (
          <div className="space-y-2">
            {applications.map((app) => (
              <button
                key={app.id}
                onClick={() => setSelectedApp(app.id)}
                className={`w-full text-left p-3 rounded text-sm ${
                  selectedApp === app.id
                    ? "bg-blue-600 text-white"
                    : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                }`}
              >
                <div className="font-medium">Application #{app.id}</div>
                <div className="text-xs opacity-70">
                  Job #{app.job_id} · {app.status}
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Main content */}
      <div className="flex-1 p-6 overflow-y-auto">
        {!selectedApp ? (
          <div className="text-slate-500 text-center mt-20">
            Select an application from the list
          </div>
        ) : !appDetail ? (
          <div className="text-slate-500 text-center mt-20">Loading...</div>
        ) : (
          <div>
            <div className="flex items-center justify-between mb-6">
              <h2 className="text-xl font-bold text-slate-200">
                Application #{appDetail.id}
              </h2>
              <span className="px-3 py-1 bg-slate-700 text-slate-300 rounded text-sm">
                {appDetail.status}
              </span>
            </div>

            {/* Document panels */}
            <div className="grid grid-cols-2 gap-6">
              {/* Resume */}
              <div className="bg-slate-800 rounded p-4">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="font-bold text-slate-200">Resume</h3>
                  <div className="flex gap-2">
                    <button
                      onClick={() => generateDoc.mutate({ appId: appDetail.id, docType: "resume" })}
                      disabled={generateDoc.isPending}
                      className="px-3 py-1 bg-blue-600 text-white rounded text-sm hover:bg-blue-500 disabled:opacity-50"
                    >
                      {generateDoc.isPending ? "Generating..." : resumeDoc ? "Regenerate" : "Generate"}
                    </button>
                    {resumeDoc && (
                      <button
                        onClick={() => setEditingDoc({ id: resumeDoc.id, type: "resume", source: resumeDoc.latex_source })}
                        className="px-3 py-1 bg-slate-600 text-white rounded text-sm hover:bg-slate-500"
                      >
                        Edit
                      </button>
                    )}
                    {resumeDoc && (
                      <a
                        href={`/api/apply/applications/${appDetail.id}/export/${resumeDoc.id}`}
                        className="px-3 py-1 bg-green-600 text-white rounded text-sm hover:bg-green-500"
                      >
                        PDF
                      </a>
                    )}
                  </div>
                </div>
                {resumeDoc ? (
                  <pre className="text-xs text-slate-400 bg-slate-900 p-3 rounded max-h-96 overflow-auto whitespace-pre-wrap">
                    {resumeDoc.latex_source}
                  </pre>
                ) : (
                  <p className="text-slate-500 text-sm">
                    Click Generate to create a tailored resume.
                  </p>
                )}
              </div>

              {/* Cover Letter */}
              <div className="bg-slate-800 rounded p-4">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="font-bold text-slate-200">Cover Letter</h3>
                  <div className="flex gap-2">
                    <button
                      onClick={() => generateDoc.mutate({ appId: appDetail.id, docType: "cover_letter" })}
                      disabled={generateDoc.isPending}
                      className="px-3 py-1 bg-blue-600 text-white rounded text-sm hover:bg-blue-500 disabled:opacity-50"
                    >
                      {generateDoc.isPending ? "Generating..." : coverDoc ? "Regenerate" : "Generate"}
                    </button>
                    {coverDoc && (
                      <button
                        onClick={() => setEditingDoc({ id: coverDoc.id, type: "cover_letter", source: coverDoc.latex_source })}
                        className="px-3 py-1 bg-slate-600 text-white rounded text-sm hover:bg-slate-500"
                      >
                        Edit
                      </button>
                    )}
                    {coverDoc && (
                      <a
                        href={`/api/apply/applications/${appDetail.id}/export/${coverDoc.id}`}
                        className="px-3 py-1 bg-green-600 text-white rounded text-sm hover:bg-green-500"
                      >
                        PDF
                      </a>
                    )}
                  </div>
                </div>
                {coverDoc ? (
                  <pre className="text-xs text-slate-400 bg-slate-900 p-3 rounded max-h-96 overflow-auto whitespace-pre-wrap">
                    {coverDoc.latex_source}
                  </pre>
                ) : (
                  <p className="text-slate-500 text-sm">
                    Click Generate to create a tailored cover letter.
                  </p>
                )}
              </div>
            </div>

            {/* Edit modal */}
            {editingDoc && (
              <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
                <div className="bg-slate-800 rounded-lg p-6 w-3/4 max-h-[80vh] flex flex-col">
                  <h3 className="text-lg font-bold text-slate-200 mb-4">
                    Edit {editingDoc.type === "resume" ? "Resume" : "Cover Letter"}
                  </h3>
                  <textarea
                    value={editingDoc.source}
                    onChange={(e) => setEditingDoc({ ...editingDoc, source: e.target.value })}
                    className="flex-1 bg-slate-900 text-slate-300 p-4 rounded font-mono text-sm resize-none min-h-[400px]"
                  />
                  <div className="flex justify-end gap-3 mt-4">
                    <button
                      onClick={() => setEditingDoc(null)}
                      className="px-4 py-2 bg-slate-600 text-white rounded hover:bg-slate-500"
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
                      className="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-500 disabled:opacity-50"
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
