import type { DiffLine } from "./api";

const signs = { same: " ", added: "+", removed: "−" } as const;
const words = {
  same: "Unchanged",
  added: "Added",
  removed: "Removed",
} as const;

/** What changed between two texts: additions and removals in color, with each
 * line's number before and after, and gaps for the unchanged lines between. */
export function Diff({
  lines,
  label,
}: Readonly<{ lines: DiffLine[]; label: string }>) {
  if (!lines.length) return <p className="muted">The text didn't change.</p>;
  const added = lines.filter((line) => line.kind === "added").length;
  const removed = lines.filter((line) => line.kind === "removed").length;

  return (
    <figure className="diff-figure">
      <figcaption className="muted">
        {added} {added === 1 ? "line" : "lines"} added, {removed}{" "}
        {removed === 1 ? "line" : "lines"} removed
      </figcaption>
      <div className="diff-scroll">
        <table className="diff" aria-label={label}>
          <thead className="visually-hidden">
            <tr>
              <th scope="col">Line before</th>
              <th scope="col">Line after</th>
              <th scope="col">Change</th>
              <th scope="col">Text</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((line, at) =>
              line.kind === "gap" ? (
                <tr key={at} className="diff-gap">
                  <td colSpan={4}>
                    {line.lines} unchanged {line.lines === 1 ? "line" : "lines"}
                  </td>
                </tr>
              ) : (
                <tr key={at} className={`diff-${line.kind}`}>
                  <td className="diff-number">{line.old}</td>
                  <td className="diff-number">{line.new}</td>
                  <td className="diff-sign">
                    <span aria-hidden="true">{signs[line.kind]}</span>
                    <span className="visually-hidden">{words[line.kind]}</span>
                  </td>
                  <td className="diff-text">{line.text}</td>
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>
    </figure>
  );
}
