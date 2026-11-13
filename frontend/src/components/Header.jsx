function StatusBadge({ health }) {
  let state = "checking";
  let label = "Connecting…";
  let detail = "";
  if (health?.error) {
    state = "offline";
    label = "Offline";
    detail = health.error;
  } else if (health) {
    if (health.database !== "ok") {
      state = "offline";
      label = "Database offline";
      detail = health.database_error || "Start Docker: docker compose up -d";
    } else if (health.models === "loading" || health.models === "not loaded") {
      state = "warming";
      label = "Warming up";
      detail = "Loading the search models. The first answer can take a minute.";
    } else if (!health.ai_keys?.gemini && !health.ai_keys?.groq) {
      state = "warming";
      label = "No AI key";
      detail = "Set GEMINI_API_KEY or GROQ_API_KEY in .env; until then only page links are given.";
    } else {
      state = "online";
      label = "Online";
      detail = `${health.embedded_chunks?.toLocaleString() ?? "?"} passages from university pages`;
    }
  }
  return (
    <span className={`status status-${state}`} title={detail}>
      <span className="status-dot" aria-hidden="true" />
      {label}
    </span>
  );
}

export default function Header({ health, campuses, campus, onCampusChange, onNewChat, canStartNew }) {
  return (
    <header className="header">
      <div className="header-inner">
        <a className="brand" href="https://www.bahria.edu.pk/" target="_blank" rel="noreferrer" title="bahria.edu.pk">
          <span className="brand-logo">
            <img src="/bu-logo.png" alt="Bahria University" />
          </span>
          <span className="brand-text">
            <span className="brand-name">BU InfoBot</span>
            <span className="brand-tagline">Bahria University · Discovering Knowledge</span>
          </span>
        </a>
        <div className="header-actions">
          <StatusBadge health={health} />
          <label className="campus-picker">
            <span className="visually-hidden">Campus</span>
            <select value={campus} onChange={(e) => onCampusChange(e.target.value)} title="Prefer answers for this campus">
              <option value="">All campuses</option>
              {campuses.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="new-chat" onClick={onNewChat} disabled={!canStartNew} title="Start a new conversation">
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
              <path d="M12 5v14M5 12h14" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" fill="none" />
            </svg>
            <span className="new-chat-label">New chat</span>
          </button>
        </div>
      </div>
    </header>
  );
}
