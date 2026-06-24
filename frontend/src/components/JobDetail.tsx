export default function JobDetail({ jobId, onClose }: { jobId: number; onClose: () => void }) {
  return (
    <div className="w-96 border-l border-slate-700 pl-6">
      <div className="flex justify-between items-center mb-4">
        <h2 className="text-lg font-bold">Job #{jobId}</h2>
        <button onClick={onClose} className="text-slate-400 hover:text-slate-200">✕</button>
      </div>
      <p className="text-slate-400">Loading...</p>
    </div>
  );
}
