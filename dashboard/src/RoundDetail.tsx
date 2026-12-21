import { type ReactNode, useCallback } from "react";
import { api, type Measures, type Round, type VersionScores } from "./api";
import {
  cost,
  dateTime,
  duration,
  gradeScore,
  money,
  percent,
  setName,
  words,
} from "./format";
import { Loading, Problem } from "./Page";
import { isOpen, roundStatuses, verdict } from "./rounds";
import { Chip, RunStatusChip } from "./StatusChip";
import { useData } from "./useData";

export function RoundStatusChip({ round }: Readonly<{ round: Round }>) {
  const [tone, label] = roundStatuses[round.status];
  return <Chip tone={tone}>{label}</Chip>;
}

export function VerdictChip({ round }: Readonly<{ round: Round }>) {
  if (round.kept === null)
    return <span className="muted">{verdict(round)}</span>;
  return round.kept ? (
    <Chip tone="green">Kept</Chip>
  ) : (
    <Chip tone="red">Rolled back</Chip>
  );
}

export function Meter({
  label,
  value,
  max,
}: Readonly<{ label: string; value: number; max: number }>) {
  return (
    <meter
      className="meter"
      aria-label={label}
      min={0}
      max={max}
      value={Math.min(value, max)}
    />
  );
}

const MEASURES: [string, (scores: VersionScores) => string][] = [
  ["Accuracy", (scores) => percent(scores.accuracy)],
  [
    "Grade",
    (scores) => (scores.grade === null ? "No grade" : gradeScore(scores.grade)),
  ],
  ["Model cost per claim", (scores) => cost(scores.cost_per_claim)],
  ["Time per claim", (scores) => duration(scores.seconds_per_claim)],
  ["Runs", (scores) => String(scores.runs)],
];

function HeldOutTable({ round }: Readonly<{ round: Round }>) {
  const before = round.held_out_before;
  const after = round.held_out_after;
  if (!before || !after) return null;
  return (
    <table
      className="held-out-table"
      aria-label={`Held-out scores before and after round ${String(round.number)}`}
    >
      <thead>
        <tr>
          <th scope="col">Held-out</th>
          <th scope="col" className="number">
            Version {round.current_version}
          </th>
          <th scope="col" className="number">
            Version {round.version_tried}
          </th>
        </tr>
      </thead>
      <tbody>
        {MEASURES.map(([name, shown]) => (
          <tr key={name}>
            <th scope="row">{name}</th>
            <td className="number">{shown(before)}</td>
            <td className="number">{shown(after)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Decisions({ round }: Readonly<{ round: Round }>) {
  if (!round.decisions.length)
    return (
      <p className="muted">No handler has approved or rejected anything yet.</p>
    );
  return (
    <ol className="decisions">
      {round.decisions.map((decision) => (
        <li key={decision.decision_id}>
          <Chip tone={decision.decision === "approve" ? "green" : "red"}>
            {decision.decision === "approve" ? "Approved" : "Rejected"}
          </Chip>{" "}
          the {decision.kind === "change" ? "change" : "recipe"}:{" "}
          {decision.handler ?? decision.handler_id},{" "}
          <span className="mono">{dateTime(decision.decided_at)}</span>
          {decision.reason && <p className="prose">“{decision.reason}”</p>}
        </li>
      ))}
    </ol>
  );
}

function grade(measures: Measures | null): string {
  if (!measures) return "Running";
  return measures.grade === null ? "No grade" : gradeScore(measures.grade);
}

/** A reason as a sentence, such as "Accuracy improved by more than the noise." */
function sentence(text: string): string {
  const capital = text.charAt(0).toUpperCase() + text.slice(1);
  return /[.!?]$/.test(capital) ? capital : `${capital}.`;
}

function Evaluations({ roundId }: Readonly<{ roundId: string }>) {
  const load = useCallback(() => api.round(roundId), [roundId]);
  const { data, failed } = useData(load, true);
  if (failed)
    return (
      <Problem>The round's evaluations can't be loaded right now.</Problem>
    );
  if (!data) return <Loading>Loading the evaluations</Loading>;
  if (!data.evaluations.length)
    return <p className="muted">No evaluations yet.</p>;
  return (
    <table aria-label="The round's evaluations">
      <thead>
        <tr>
          <th scope="col">Evaluation</th>
          <th scope="col">Version</th>
          <th scope="col">Set</th>
          <th scope="col">State</th>
          <th scope="col" className="number">
            Accuracy
          </th>
          <th scope="col" className="number">
            Grade
          </th>
        </tr>
      </thead>
      <tbody>
        {data.evaluations.map((evaluation) => (
          <tr key={evaluation.run_id}>
            <td className="mono">
              <a href={`#/scoreboard/${evaluation.run_id}`}>
                {evaluation.run_id}
              </a>
            </td>
            <td className="mono">{evaluation.config_version}</td>
            <td>{setName(evaluation)}</td>
            <td>
              <RunStatusChip status={evaluation.status} />
            </td>
            <td className="number">
              {evaluation.measures
                ? percent(evaluation.measures.accuracy)
                : "Running"}
            </td>
            <td className="number">{grade(evaluation.measures)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** One round in full: what it tried and why, the verdict, who decided what, its
 * evaluations and its cost. An open round gives where it has got to, shown under
 * its title, and the proposal waiting, shown under its facts. */
export function RoundDetail({
  round,
  progress,
  children,
}: Readonly<{ round: Round; progress?: ReactNode; children?: ReactNode }>) {
  const open = isOpen(round);
  return (
    <section className="panel" aria-labelledby={`round-${round.round_id}`}>
      <div className="panel-title">
        <h2 id={`round-${round.round_id}`}>Round {round.number}</h2>
        <RoundStatusChip round={round} />
      </div>
      {progress}
      <dl className="facts">
        <div>
          <dt>Started by</dt>
          <dd>{round.started_by}</dd>
        </div>
        <div>
          <dt>Started</dt>
          <dd className="mono">{dateTime(round.started_at)}</dd>
        </div>
        <div>
          <dt>Started from</dt>
          <dd className="mono">Version {round.current_version}</dd>
        </div>
        <div>
          <dt>Recipe</dt>
          <dd className="mono">Version {round.recipe_version}</dd>
        </div>
        <div>
          <dt>Version tried</dt>
          <dd className="mono">
            {round.version_tried === null ? (
              "None"
            ) : (
              <a href={`#/configuration/${String(round.version_tried)}`}>
                Version {round.version_tried}
              </a>
            )}
          </dd>
        </div>
        {round.tried && (
          <div>
            <dt>Model tried</dt>
            <dd className="mono">
              {round.tried.model},{" "}
              {words(round.tried.reasoning_effort).toLowerCase()} effort
            </dd>
          </div>
        )}
        <div>
          <dt>{open ? "Spent" : "Cost"}</dt>
          <dd className="mono">
            {cost(round.spent)} of {money(round.spending_limit)}
            {open && (
              <Meter
                label="Spent of the round's limit"
                value={round.spent}
                max={round.spending_limit}
              />
            )}
          </dd>
        </div>
      </dl>
      {children}
      {round.tried && (
        <>
          <h3>The improver's reason</h3>
          <p className="prose">{round.tried.reason}</p>
        </>
      )}
      {(!open || round.kept !== null) && (
        <>
          <h3>The verdict</h3>
          <p>
            <VerdictChip round={round} />{" "}
            {round.why && <span>{sentence(round.why)}</span>}
          </p>
          <HeldOutTable round={round} />
        </>
      )}
      <h3>Who approved or rejected what</h3>
      <Decisions round={round} />
      <h3>Evaluations</h3>
      <Evaluations roundId={round.round_id} />
    </section>
  );
}
