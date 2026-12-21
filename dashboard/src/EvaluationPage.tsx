import { type ReactNode, useCallback } from "react";
import { api, type Evaluation, type ScoredClaim } from "./api";
import {
  check,
  cost,
  dateTime,
  decisionLabels,
  duration,
  money,
  gradeScore,
  percent,
  setName,
} from "./format";
import { Grade } from "./ScoreboardPage";
import { RunStatusChip, StatusChip } from "./StatusChip";
import { useData } from "./useData";

function Measures({ evaluation }: Readonly<{ evaluation: Evaluation }>) {
  const measures = evaluation.measures;
  if (!measures) {
    return (
      <p className="muted">
        The measures come when the evaluation ends. It has run for{" "}
        <span className="mono">{duration(evaluation.seconds)}</span> so far.
      </p>
    );
  }
  const facts: [string, ReactNode][] = [
    ["Decisions right", percent(measures.decision_accuracy)],
    ["Right with the payout", percent(measures.accuracy)],
    ["Judge's grade", <Grade key="grade" grade={measures.grade} />],
    ["Cost of mistakes", money(measures.mistake_cost)],
    ["Straight through", percent(measures.straight_through)],
    ["Model cost per claim", cost(measures.cost_per_claim)],
    ["Judge's cost", cost(measures.judge_cost)],
    ["Time per claim", duration(measures.seconds_per_claim)],
    ["Run time", duration(evaluation.seconds)],
  ];
  return (
    <dl className="facts measures">
      {facts.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd className="mono">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Answer({
  decision,
  payout,
}: Readonly<{ decision: ScoredClaim["decision"]; payout: number | null }>) {
  if (decision === null) return <span className="muted">Undecided</span>;
  return (
    <>
      {decisionLabels[decision]}{" "}
      <span className="mono">{money(payout ?? 0)}</span>
    </>
  );
}

/** A copy's grade from the judge: its letter and score, or not graded. */
function CopyGrade({ claim }: Readonly<{ claim: ScoredClaim }>) {
  if (claim.grade === null || claim.letter === null) {
    return <span className="muted not-yet">Not graded</span>;
  }
  return (
    <>
      <span className={`letter letter-${claim.letter}`}>{claim.letter}</span>{" "}
      {gradeScore(claim.grade)}
    </>
  );
}

function ScoredClaims({ claims }: Readonly<{ claims: ScoredClaim[] }>) {
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">Copy</th>
            <th scope="col">Customer</th>
            <th scope="col">State</th>
            <th scope="col">Handler's decision</th>
            <th scope="col">Agent's decision</th>
            <th scope="col">Result</th>
            <th scope="col" className="number">
              Cost of the mistake
            </th>
            <th scope="col" className="number">
              Grade
            </th>
            <th scope="col">Same grounds</th>
            <th scope="col">Same section</th>
            <th scope="col" className="number">
              Time
            </th>
            <th scope="col" className="number">
              Model cost
            </th>
          </tr>
        </thead>
        <tbody>
          {claims.map((claim) => (
            <tr key={claim.claim_id} className={claim.right ? "" : "miss"}>
              <td className="mono">
                <a href={`#/claims/${claim.claim_id}`}>{claim.claim_id}</a>
              </td>
              <td>{claim.customer_name}</td>
              <td>
                <StatusChip status={claim.status} />
              </td>
              <td>
                <Answer
                  decision={claim.handler_decision}
                  payout={claim.handler_payout}
                />
              </td>
              <td>
                <Answer decision={claim.decision} payout={claim.payout} />
              </td>
              <td>
                <span className={claim.right ? "result right" : "result miss"}>
                  {claim.right ? "Right" : "Miss"}
                </span>
              </td>
              <td className="number">
                {claim.mistake_cost > 0 && money(claim.mistake_cost)}
              </td>
              <td className="number">
                <CopyGrade claim={claim} />
              </td>
              <td>
                {claim.same_grounds !== null && check(claim.same_grounds)}
              </td>
              <td>
                {claim.same_section !== null && check(claim.same_section)}
              </td>
              <td className="number">{duration(claim.seconds)}</td>
              <td className="number">{cost(claim.cost)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EvaluationDetails({
  evaluation,
}: Readonly<{ evaluation: Evaluation }>) {
  return (
    <>
      <section className="panel" aria-labelledby="evaluation">
        <div className="claim-title">
          <h1 id="evaluation" className="mono">
            {evaluation.run_id}
          </h1>
          <RunStatusChip status={evaluation.status} />
        </div>
        <p className="run-meta muted">
          <span>{setName(evaluation)}</span>
          <span>
            <span className="mono">{evaluation.max_concurrency}</span> claim
            agents at once
          </span>
          <span className="mono">
            {evaluation.model}, {evaluation.reasoning_effort} reasoning
          </span>
          <span>
            Started{" "}
            <time className="mono" dateTime={evaluation.started_at}>
              {dateTime(evaluation.started_at)}
            </time>
          </span>
        </p>
        <Measures evaluation={evaluation} />
      </section>
      <section className="panel" aria-labelledby="copies">
        <h2 id="copies">Each claim against the handler's decision</h2>
        <ScoredClaims claims={evaluation.claims} />
      </section>
    </>
  );
}

export function EvaluationPage({ runId }: Readonly<{ runId: string }>) {
  const load = useCallback(() => api.evaluation(runId), [runId]);
  const { data: evaluation, failed } = useData(load, true);

  return (
    <>
      <p className="back">
        <a href="#/scoreboard">Back to the scoreboard</a>
      </p>
      {failed && (
        <p role="alert" className="alert">
          This evaluation can't be loaded right now. The page keeps trying.
        </p>
      )}
      {evaluation && <EvaluationDetails evaluation={evaluation} />}
    </>
  );
}
