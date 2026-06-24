import { useState } from "react";
import { apiPost } from "../api/client";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export default function LLMChat() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  const send = async () => {
    if (!input.trim() || loading) return;
    const userMsg: ChatMessage = { role: "user", content: input };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);
    try {
      const res = await apiPost<{ response: string }>("/profile/chat", {
        message: input,
      });
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: res.response },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: "Error: could not reach LLM." },
      ]);
    }
    setLoading(false);
  };

  return (
    <div className="border border-slate-700 rounded-lg flex flex-col h-80">
      <div className="px-3 py-2 border-b border-slate-700 text-sm font-medium text-slate-400">
        Profile Assistant
      </div>
      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {messages.length === 0 && (
          <p className="text-slate-500 text-sm">
            Ask me to help clarify your skills or challenge vague claims.
          </p>
        )}
        {messages.map((m, i) => (
          <div
            key={i}
            className={`text-sm rounded-lg px-3 py-2 max-w-[80%] ${
              m.role === "user"
                ? "ml-auto bg-blue-600 text-white"
                : "bg-slate-700 text-slate-200"
            }`}
          >
            {m.content}
          </div>
        ))}
        {loading && (
          <div className="bg-slate-700 text-slate-400 text-sm rounded-lg px-3 py-2 max-w-[80%] animate-pulse">
            Thinking...
          </div>
        )}
      </div>
      <div className="flex gap-2 p-3 border-t border-slate-700">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
          placeholder="Ask about your profile..."
          className="flex-1 px-3 py-2 bg-slate-800 border border-slate-600 rounded-lg text-sm text-slate-200 focus:border-blue-500 focus:outline-none"
        />
        <button
          onClick={send}
          disabled={loading}
          className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-500 disabled:opacity-50"
        >
          Send
        </button>
      </div>
    </div>
  );
}
