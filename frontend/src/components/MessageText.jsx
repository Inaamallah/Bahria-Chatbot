// The reply text as the generator writes it: sentences ending in citations such as [S2], bare links,
// **bold**, and short lists ("- item" or "1. item"). Citations become small numbered links to the source page.

const INLINE = /(\[S\d+\](?:\s*\[S\d+\])*)|(https?:\/\/[^\s<>()\[\]]+[^\s<>()\[\].,;:!?'"])|(\*\*[^*]+\*\*)/g;

function Citation({ number, source }) {
  const label = source?.title || `Source ${number}`;
  if (source?.url) {
    return (
      <a className="citation" href={source.url} target="_blank" rel="noreferrer" title={label}>
        {number}
      </a>
    );
  }
  return (
    <span className="citation" title={label}>
      {number}
    </span>
  );
}

function inlineParts(text, sources, keyPrefix) {
  const parts = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const key = `${keyPrefix}-${match.index}`;
    if (match[1]) {
      const numbers = [...match[1].matchAll(/\[S(\d+)\]/g)].map((m) => Number(m[1]));
      parts.push(
        <span className="citations" key={key}>
          {numbers.map((n) => (
            <Citation key={n} number={n} source={sources.find((s) => s.number === n)} />
          ))}
        </span>,
      );
    } else if (match[2]) {
      parts.push(
        <a key={key} href={match[2]} target="_blank" rel="noreferrer">
          {match[2].replace(/^https?:\/\/(www\.)?/, "")}
        </a>,
      );
    } else {
      parts.push(<strong key={key}>{match[3].slice(2, -2)}</strong>);
    }
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

const BULLET = /^\s*(?:[-*•]|\d+[.)])\s+/;

export default function MessageText({ text, sources = [] }) {
  // group lines: list items together, other lines as paragraphs
  const blocks = [];
  for (const line of text.split(/\n/)) {
    if (!line.trim()) continue;
    if (BULLET.test(line)) {
      const item = line.replace(BULLET, "");
      const ordered = /^\s*\d/.test(line);
      const previous = blocks[blocks.length - 1];
      if (previous?.type === "list" && previous.ordered === ordered) previous.items.push(item);
      else blocks.push({ type: "list", ordered, items: [item] });
    } else {
      blocks.push({ type: "paragraph", text: line });
    }
  }
  return (
    <div className="message-text" dir="auto">
      {blocks.map((block, i) => {
        if (block.type === "paragraph") return <p key={i}>{inlineParts(block.text, sources, i)}</p>;
        const List = block.ordered ? "ol" : "ul";
        return (
          <List key={i}>
            {block.items.map((item, j) => (
              <li key={j}>{inlineParts(item, sources, `${i}-${j}`)}</li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
