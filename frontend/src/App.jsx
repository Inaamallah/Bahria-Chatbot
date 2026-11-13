import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { askQuestion, getCampuses, getHealth } from "./api.js";
import Header from "./components/Header.jsx";
import ChatMessage, { ThinkingMessage } from "./components/ChatMessage.jsx";
import Composer from "./components/Composer.jsx";
import WelcomeScreen from "./components/WelcomeScreen.jsx";

const SAVED_CHAT = "bu-infobot-chat";
const SAVED_CAMPUS = "bu-infobot-campus";

function load(key, fallback) {
  try {
    const value = localStorage.getItem(key);
    return value === null ? fallback : JSON.parse(value);
  } catch {
    return fallback;
  }
}

function save(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // private window or storage blocked: the chat still works, it is just not kept
  }
}

let nextId = Date.now();
const newId = () => String(nextId++);

export default function App() {
  const [messages, setMessages] = useState(() => load(SAVED_CHAT, []));
  const [campus, setCampus] = useState(() => load(SAVED_CAMPUS, ""));
  const [campuses, setCampuses] = useState([]);
  const [health, setHealth] = useState(null);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState(null); // {startedAt} while a question is being answered
  const abort = useRef(null);
  const bottom = useRef(null);

  const campusNames = useMemo(() => Object.fromEntries(campuses.map((c) => [c.code, c.name])), [campuses]);

  useEffect(() => save(SAVED_CHAT, messages), [messages]);
  useEffect(() => save(SAVED_CAMPUS, campus), [campus]);

  useEffect(() => {
    getCampuses().then(setCampuses).catch(() => setCampuses([]));
  }, []);

  // poll the server's health: often while it starts up, rarely once it is ready
  useEffect(() => {
    let timer;
    let stopped = false;
    async function check() {
      let next;
      try {
        next = await getHealth();
      } catch (e) {
        next = { error: e.message };
      }
      if (stopped) return;
      setHealth(next);
      const ready = !next.error && next.database === "ok" && next.models !== "loading" && next.models !== "not loaded";
      timer = setTimeout(check, ready ? 30000 : 4000);
    }
    check();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, pending]);

  const ask = useCallback(
    async (question, earlier) => {
      const controller = new AbortController();
      abort.current = controller;
      setPending({ startedAt: Date.now() });
      const history = earlier
        .filter((m) => !m.error && m.text)
        .map((m) => ({ role: m.role, text: m.text }));
      try {
        const result = await askQuestion({ question, campus, history, signal: controller.signal });
        const text = result.reply?.text || "I could not find anything about that on the university pages.";
        setMessages((list) => [
          ...list,
          {
            id: newId(),
            role: "assistant",
            text,
            reply: result.reply,
            campusSearched: result.campus,
            campusChosen: Boolean(campus),
          },
        ]);
      } catch (e) {
        if (controller.signal.aborted) return;
        setMessages((list) => [...list, { id: newId(), role: "assistant", error: e.message, question }]);
      } finally {
        if (abort.current === controller) {
          abort.current = null;
          setPending(null);
        }
      }
    },
    [campus],
  );

  function send(question) {
    if (pending) return;
    const earlier = messages;
    setMessages([...earlier, { id: newId(), role: "user", text: question, campus: campus || null }]);
    setDraft("");
    ask(question, earlier);
  }

  function retry(errorMessage) {
    if (pending) return;
    const index = messages.findIndex((m) => m.id === errorMessage.id);
    const kept = messages.slice(0, index); // ends with the question that failed
    setMessages(kept);
    ask(errorMessage.question, kept.slice(0, -1));
  }

  function newChat() {
    abort.current?.abort();
    abort.current = null;
    setPending(null);
    setMessages([]);
    setDraft("");
  }

  const disabledReason = health?.error ? health.error : health && health.database !== "ok" ? "The chatbot's database is offline. Start Docker and wait a moment." : "";
  const lastError = [...messages].reverse().find((m) => m.error);

  return (
    <div className="app">
      <Header
        health={health}
        campuses={campuses}
        campus={campus}
        onCampusChange={setCampus}
        onNewChat={newChat}
        canStartNew={messages.length > 0 || Boolean(pending)}
      />
      <main className="chat" aria-label="Conversation">
        <div className="chat-inner">
          {messages.length === 0 && !pending ? (
            <WelcomeScreen onPick={send} />
          ) : (
            messages.map((m) => (
              <ChatMessage
                key={m.id}
                message={m}
                campusNames={campusNames}
                onRetry={m === lastError && m === messages[messages.length - 1] && !pending ? () => retry(m) : null}
              />
            ))
          )}
          {pending && <ThinkingMessage startedAt={pending.startedAt} />}
          <div ref={bottom} />
        </div>
      </main>
      <div className="composer-area">
        <Composer value={draft} onChange={setDraft} onSend={send} busy={Boolean(pending)} disabledReason={disabledReason} />
      </div>
    </div>
  );
}
