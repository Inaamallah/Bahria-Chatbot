// Calls to the chat API (backend/chat_api/server.py). In development Vite passes /api on to port 8000;
// in production the API serves this frontend itself, so the same relative paths work in both.

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(path, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    });
  } catch {
    throw new Error("The chatbot server is not running. Start it with `python -m chat_api` in backend/.");
  }
  if (!response.ok) {
    let message = `The server answered ${response.status}.`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail) && body.detail[0]?.msg) message = body.detail[0].msg;
    } catch {
      // not JSON (for example the Vite proxy's own error page): keep the status message
      if (response.status === 502 || response.status === 504)
        message = "The chatbot server is not running. Start it with `python -m chat_api` in backend/.";
    }
    throw new Error(message);
  }
  return response.json();
}

export function getHealth() {
  return request("/api/health");
}

export function getCampuses() {
  return request("/api/campuses");
}

// history: the earlier messages as [{role: "user" | "assistant", text}], oldest first
export function askQuestion({ question, campus, history, signal }) {
  return request("/api/chat", {
    method: "POST",
    body: JSON.stringify({ question, campus: campus || null, history }),
    signal,
  });
}
