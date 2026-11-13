import { useEffect, useState } from "react";
import MessageText from "./MessageText.jsx";
import SourceList from "./SourceList.jsx";

function BotAvatar() {
  return (
    <div className="avatar avatar-bot" aria-hidden="true">
      <img src="/bu-logo.png" alt="" />
    </div>
  );
}

export function ThinkingMessage({ startedAt }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - startedAt) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [startedAt]);
  const step = seconds < 4 ? "Reading your question" : seconds < 12 ? "Searching university pages" : "Writing the answer";
  return (
    <div className="message message-bot" aria-live="polite">
      <BotAvatar />
      <div className="bubble bubble-bot bubble-thinking">
        <span className="dots" aria-hidden="true">
          <span />
          <span />
          <span />
        </span>
        <span className="thinking-text">
          {step}… {seconds >= 3 && <span className="muted">{seconds}s</span>}
        </span>
      </div>
    </div>
  );
}

export default function ChatMessage({ message, campusNames, onRetry }) {
  if (message.role === "user") {
    return (
      <div className="message message-user">
        <div className="bubble bubble-user" dir="auto">
          {message.campus && <span className="bubble-campus">{campusNames[message.campus] || message.campus}</span>}
          {message.text}
        </div>
      </div>
    );
  }

  if (message.error) {
    return (
      <div className="message message-bot">
        <BotAvatar />
        <div className="bubble bubble-bot bubble-error" role="alert">
          <p>{message.error}</p>
          {onRetry && (
            <button type="button" className="secondary-button" onClick={onRetry}>
              Try again
            </button>
          )}
        </div>
      </div>
    );
  }

  const reply = message.reply;
  return (
    <div className="message message-bot">
      <BotAvatar />
      <div className={`bubble bubble-bot ${reply?.fallback ? "bubble-fallback" : ""}`}>
        {reply?.fallback && <div className="notice">I could not write a checked answer from the university pages.</div>}
        <MessageText text={message.text} sources={reply?.sources || []} />
        <SourceList sources={reply?.sources} campusNames={campusNames} />
        {message.campusSearched && !message.campusChosen && (
          <div className="footnote">Searched with a preference for {campusNames[message.campusSearched] || message.campusSearched}.</div>
        )}
      </div>
    </div>
  );
}
