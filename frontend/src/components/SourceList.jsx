import { useState } from "react";

function SourceItem({ source, campusNames }) {
  const [open, setOpen] = useState(false);
  let host = "";
  try {
    host = source.url ? new URL(source.url).hostname.replace(/^www\./, "") : "";
  } catch {
    host = "";
  }
  return (
    <li className={`source ${source.cited ? "source-cited" : ""}`}>
      <div className="source-head">
        <span className="source-number">{source.number}</span>
        <div className="source-title-block">
          {source.url ? (
            <a className="source-title" href={source.url} target="_blank" rel="noreferrer">
              {source.title || source.url}
            </a>
          ) : (
            <span className="source-title">{source.title || "Untitled page"}</span>
          )}
          <span className="source-meta">
            {host}
            {source.campus && <span className="campus-tag">{campusNames[source.campus] || source.campus}</span>}
          </span>
        </div>
        {source.preview && (
          <button
            type="button"
            className="source-toggle"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            title={open ? "Hide the text" : "Show the text this answer used"}
          >
            {open ? "Hide" : "Text"}
          </button>
        )}
      </div>
      {open && (
        <p className="source-preview" dir="auto">
          {source.preview}
        </p>
      )}
    </li>
  );
}

export default function SourceList({ sources, campusNames }) {
  const [showAll, setShowAll] = useState(false);
  if (!sources?.length) return null;
  const cited = sources.filter((s) => s.cited);
  const shown = showAll || !cited.length ? sources : cited;
  const hidden = sources.length - shown.length;
  return (
    <div className="sources">
      <div className="sources-label">{cited.length ? "Sources" : "Pages that may help"}</div>
      <ul>
        {shown.map((source) => (
          <SourceItem key={source.number} source={source} campusNames={campusNames} />
        ))}
      </ul>
      {(hidden > 0 || (showAll && cited.length && cited.length < sources.length)) && (
        <button type="button" className="link-button" onClick={() => setShowAll(!showAll)}>
          {showAll ? "Show only the cited sources" : `Show ${hidden} more page${hidden === 1 ? "" : "s"} searched`}
        </button>
      )}
    </div>
  );
}
