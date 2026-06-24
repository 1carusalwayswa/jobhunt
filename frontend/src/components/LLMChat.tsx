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
    <div className="card flex flex-col h-80">
      <div className="px-3 py-2 border-b border-cy-border section-label">
        Profile Assistant
      </div>
      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {messages.length === 0 && (
          <p className="text-ink-200 text-sm font-mono">
            Ask me to help clarify your skills or challenge vague claims.
          </p>
        )}
        {messages.map((m, i) => (
          <div
            key={i}
            className={`text-sm rounded-sm px-3 py-2 max-w-[80%] ${
              m.role === "user"
                ? "ml-auto bg-cy text-ink-900 font-medium"
                : "bg-ink-400 text-ink-50"
            }`}
          >
            {m.content}
          </div>
        ))}
        {loading && (
          <div className="bg-ink-400 text-ink-100 text-sm rounded-sm px-3 py-2 max-w-[80%] animate-pulse font-mono">
            Thinking...
          </div>
        )}
      </div>
      <div className="flex gap-2 p-3 border-t border-cy-border">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
          placeholder="Ask about your profile..."
          className="input-field flex-1"
        />
        <button
          onClick={send}
          disabled={loading}
          className="btn-primary"
        >
          Send
        </button>
      </div>
    </div>
  );
}
