import { useId, useState } from "react";
import type { ConfigVersion, Objectives } from "./api";
import { gradeScore, percent } from "./format";
import { Empty } from "./Page";

type Verdict = "kept" | "rolled_back" | "trying";

const verdictLabels: Record<Verdict, string> = {
  kept: "Kept",
  rolled_back: "Rolled back",
  trying: "Being tried",
};

interface Point {
  number: number;
  verdict: Verdict;
  current: boolean;
  accuracy: number;
  grade: number | null;
}

interface Measure {
  title: string;
  max: number;
  ticks: number[];
  value: (point: Point) => number | null;
  format: (value: number) => string;
  objective?: number;
}

const WIDTH = 360;
const HEIGHT = 200;
const LEFT = 44;
const RIGHT = 16;
const TOP = 14;
const BOTTOM = 34;
const PLOT_WIDTH = WIDTH - LEFT - RIGHT;
const PLOT_BOTTOM = HEIGHT - BOTTOM;

function verdictOf(version: ConfigVersion): Verdict {
  if (version.kept === null) return "trying";
  return version.kept ? "kept" : "rolled_back";
}

/** The versions with held-out scores, oldest first. */
function points(versions: ConfigVersion[]): Point[] {
  return versions
    .filter((version) => version.scores?.held_out)
    .map((version) => ({
      number: version.number,
      verdict: verdictOf(version),
      current: version.current,
      accuracy: version.scores?.held_out?.accuracy ?? 0,
      grade: version.scores?.held_out?.grade ?? null,
    }))
    .sort((a, b) => a.number - b.number);
}

/** A verdict's mark: a filled dot when kept, a cross when rolled back and a
 * ring while being tried, each with a ring in the panel's color around it. */
export function Mark({
  verdict,
  x,
  y,
}: Readonly<{ verdict: Verdict; x: number; y: number }>) {
  return (
    <g className={`mark mark-${verdict}`}>
      <circle className="mark-ring" cx={x} cy={y} r={7} />
      {verdict === "kept" && (
        <circle className="mark-fill" cx={x} cy={y} r={5} />
      )}
      {verdict === "trying" && (
        <circle className="mark-line" cx={x} cy={y} r={4} />
      )}
      {verdict === "rolled_back" && (
        <path
          className="mark-line"
          d={`M${String(x - 4)},${String(y - 4)}L${String(x + 4)},${String(y + 4)}M${String(x + 4)},${String(y - 4)}L${String(x - 4)},${String(y + 4)}`}
        />
      )}
    </g>
  );
}

function Legend() {
  return (
    <ul className="chart-legend" aria-label="Verdicts">
      {(Object.keys(verdictLabels) as Verdict[]).map((verdict) => (
        <li key={verdict}>
          <svg width="16" height="16" aria-hidden="true">
            <Mark verdict={verdict} x={8} y={8} />
          </svg>
          {verdictLabels[verdict]}
        </li>
      ))}
    </ul>
  );
}

function SmallMultiple({
  measure,
  shown,
}: Readonly<{ measure: Measure; shown: Point[] }>) {
  const titleId = useId();
  const [hovered, setHovered] = useState<Point>();
  const step = PLOT_WIDTH / shown.length;
  const x = (index: number) => LEFT + step * (index + 0.5);
  const y = (value: number) =>
    PLOT_BOTTOM - (value / measure.max) * (PLOT_BOTTOM - TOP);
  const hoveredIndex = hovered ? shown.indexOf(hovered) : -1;
  const hoveredValue = hovered ? measure.value(hovered) : null;

  return (
    <figure className="small-multiple" aria-labelledby={titleId}>
      <figcaption id={titleId}>{measure.title}</figcaption>
      <div className="chart-frame">
        <svg
          viewBox={`0 0 ${String(WIDTH)} ${String(HEIGHT)}`}
          role="group"
          aria-label={`${measure.title}, by version`}
        >
          {measure.ticks.map((tick) => (
            <g key={tick} className="chart-grid">
              <line x1={LEFT} x2={WIDTH - RIGHT} y1={y(tick)} y2={y(tick)} />
              <text x={LEFT - 8} y={y(tick)} dy="0.32em" textAnchor="end">
                {measure.format(tick)}
              </text>
            </g>
          ))}
          {measure.objective !== undefined && (
            <g className="chart-objective">
              <line
                x1={LEFT}
                x2={WIDTH - RIGHT}
                y1={y(measure.objective)}
                y2={y(measure.objective)}
              />
              <text
                x={WIDTH - RIGHT}
                y={y(measure.objective) - 6}
                textAnchor="end"
              >
                Objective {measure.format(measure.objective)}
              </text>
            </g>
          )}
          {shown.map((point, index) => (
            <text
              key={point.number}
              className="chart-axis"
              x={x(index)}
              y={HEIGHT - 12}
              textAnchor="middle"
            >
              v{point.number}
            </text>
          ))}
          {shown.map((point, index) => {
            const value = measure.value(point);
            if (value === null) return null;
            const label = `Version ${String(point.number)}, ${verdictLabels[point.verdict].toLowerCase()}${point.current ? " and current" : ""}: ${measure.format(value)}`;
            return (
              <g
                key={point.number}
                className="chart-point"
                tabIndex={0}
                role="img"
                aria-label={label}
                onPointerEnter={() => {
                  setHovered(point);
                }}
                onPointerLeave={() => {
                  setHovered(undefined);
                }}
                onFocus={() => {
                  setHovered(point);
                }}
                onBlur={() => {
                  setHovered(undefined);
                }}
              >
                <circle
                  className="chart-hit"
                  cx={x(index)}
                  cy={y(value)}
                  r={12}
                />
                <Mark verdict={point.verdict} x={x(index)} y={y(value)} />
                {point.current && (
                  <text
                    className="chart-label"
                    x={x(index) + 10}
                    y={y(value) - 10}
                  >
                    {measure.format(value)}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
        {hovered && hoveredValue !== null && (
          <div
            className="chart-tooltip"
            role="status"
            style={{
              left: `${String((x(hoveredIndex) / WIDTH) * 100)}%`,
              top: `${String((y(hoveredValue) / HEIGHT) * 100)}%`,
            }}
          >
            <strong>{measure.format(hoveredValue)}</strong>
            <span>
              Version {hovered.number},{" "}
              {verdictLabels[hovered.verdict].toLowerCase()}
            </span>
          </div>
        )}
      </div>
    </figure>
  );
}

function ChartTable({ shown }: Readonly<{ shown: Point[] }>) {
  return (
    <details className="chart-table">
      <summary>The chart as a table</summary>
      <table aria-label="Held-out scores by version">
        <thead>
          <tr>
            <th scope="col">Version</th>
            <th scope="col">Verdict</th>
            <th scope="col" className="number">
              Held-out accuracy
            </th>
            <th scope="col" className="number">
              Held-out grade
            </th>
          </tr>
        </thead>
        <tbody>
          {shown.map((point) => (
            <tr key={point.number}>
              <td className="mono">Version {point.number}</td>
              <td>
                {verdictLabels[point.verdict]}
                {point.current && ", current"}
              </td>
              <td className="number">{percent(point.accuracy)}</td>
              <td className="number">
                {point.grade === null ? "No grade" : gradeScore(point.grade)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

/** Held-out accuracy and grade for each version with scores, side by side on
 * axes of their own, with the objectives marked. */
export function VersionChart({
  versions,
  objectives,
}: Readonly<{ versions: ConfigVersion[]; objectives?: Objectives }>) {
  const shown = points(versions);
  if (!shown.length)
    return (
      <Empty>
        No version has held-out scores yet. A round's first evaluations give the
        current version its scores.
      </Empty>
    );
  const measures: Measure[] = [
    {
      title: "Held-out accuracy",
      max: 1,
      ticks: [0, 0.25, 0.5, 0.75, 1],
      value: (point) => point.accuracy,
      format: percent,
      objective: objectives?.accuracy,
    },
    {
      title: "Held-out grade, from 0 for F to 3 for A",
      max: 3,
      ticks: [0, 1, 2, 3],
      value: (point) => point.grade,
      format: (value) =>
        Number.isInteger(value) ? String(value) : gradeScore(value),
      objective: objectives?.grade,
    },
  ];
  return (
    <>
      <Legend />
      <div className="small-multiples">
        {measures.map((measure) => (
          <SmallMultiple key={measure.title} measure={measure} shown={shown} />
        ))}
      </div>
      <ChartTable shown={shown} />
    </>
  );
}
