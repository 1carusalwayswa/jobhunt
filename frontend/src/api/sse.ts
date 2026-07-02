export interface SSEHandlers {
  onDelta?: (text: string) => void;
  onDone?: (data: unknown) => void;
  onError?: (message: string) => void;
}

export async function apiStream(
  path: string,
  body: unknown,
  handlers: SSEHandlers
): Promise<void> {
  const resp = await fetch(`/api${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok || !resp.body) throw new Error(`API error: ${resp.status}`);

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buf.indexOf("\n\n")) !== -1) {
      const frame = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      const eventMatch = frame.match(/^event: (.+)$/m);
      const dataMatch = frame.match(/^data: (.+)$/m);
      if (!eventMatch || !dataMatch) continue;
      const data = JSON.parse(dataMatch[1]);
      if (eventMatch[1] === "delta") handlers.onDelta?.(data.text);
      else if (eventMatch[1] === "done") handlers.onDone?.(data);
      else if (eventMatch[1] === "error") handlers.onError?.(data.error);
    }
  }
}
