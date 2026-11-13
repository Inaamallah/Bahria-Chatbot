import { useEffect, useRef } from "react";

const MAX_CHARS = 1000; // settings.CHAT_API_MAX_QUESTION_CHARS in the backend

export default function Composer({ value, onChange, onSend, busy, disabledReason }) {
  const box = useRef(null);

  // grow with the text, up to a few lines
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [value]);

  useEffect(() => {
    if (!busy) box.current?.focus();
  }, [busy]);

  const canSend = value.trim().length > 0 && !busy && !disabledReason;

  function submit(event) {
    event.preventDefault();
    if (canSend) onSend(value.trim());
  }

  return (
    <form className="composer" onSubmit={submit}>
      <div className="composer-box">
        <textarea
          ref={box}
          rows={1}
          value={value}
          maxLength={MAX_CHARS}
          placeholder="Ask about admissions, fees, programmes…"
          aria-label="Your question"
          dir="auto"
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
          }}
        />
        <button type="submit" className="send-button" disabled={!canSend} aria-label="Send">
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
            <path d="M3.4 20.4 21 12 3.4 3.6l-.1 6.5L15 12 3.3 13.9z" fill="currentColor" />
          </svg>
        </button>
      </div>
      <div className="composer-hint">
        {disabledReason || "Answers come from bahria.edu.pk pages and may be out of date. Check the linked page before you act on them."}
      </div>
    </form>
  );
}
