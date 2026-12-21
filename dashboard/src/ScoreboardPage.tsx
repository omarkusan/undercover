import { type SyntheticEvent, useState } from "react";
import { api, type ClaimSet, type EvaluationSummary } from "./api";
import { ClaimAgents } from "./ClaimAgents";
import {
  claimSetLabels,
  cost,
  duration,
  gradeScore,
  money,
  percent,
  setName,
} from "./format";
import { Empty, Loading, PageHeader, Problem } from "./Page";
import { FIRST_CLAIM_AGENTS, validClaimAgents } from "./runs";
import { RunStatusChip } from "./StatusChip";
import { useData } from "./useData";

function EvaluationForm() {
  const [claimSet, setClaimSet] = useState<ClaimSet>("evaluation");
  const [tiny, setTiny] = useState(false);
  const [claimAgents, setClaimAgents] = useState(FIRST_CLAIM_AGENTS);
  const [started, setStarted] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  const submit = (event: SyntheticEvent) => {
    event.preventDefault();
    setSending(true);
    setStarted("");
    setError("");
    void api
      .startEvaluation(claimAgents, claimSet, tiny)
      .then(
        ({ run_id }) => {
          setStarted(run_id);
        },
        (reason: unknown) => {
          setError(
            reason instanceof Error ? reason.message : "The start failed.",
          );
        },
      )
      .finally(() => {
        setSending(false);
      });
  };

  return (
    <section className="panel" aria-labelledby="start-evaluation">
      <h2 id="start-evaluation">Start an evaluation</h2>
      <p className="muted panel-intro">
        An evaluation works copies of a labeled set's claims, so the queue is
        left as it was, and scores the agent's decisions against the handlers'.
      </p>
      <form className="start-form" onSubmit={submit}>
        <span className="field-pair">
          <label htmlFor="claim-set">Claims</label>
          <select
            id="claim-set"
            value={claimSet}
            onChange={(event) => {
              setClaimSet(event.target.value as ClaimSet);
            }}
          >
            <option value="evaluation">{claimSetLabels.evaluation}</option>
            <option value="held_out">{claimSetLabels.held_out}</option>
          </select>
        </span>
        <label className="check">
          <input
            type="checkbox"
            checked={tiny}
            onChange={(event) => {
              setTiny(event.target.checked);
            }}
          />
          Only the five tiny claims
        </label>
        <ClaimAgents value={claimAgents} onChange={setClaimAgents} />
        <button
          type="submit"
          disabled={sending || !validClaimAgents(claimAgents)}
        >
          Start evaluation
        </button>
        {started && (
          <p role="status" className="started">
            Started <span className="mono">{started}</span>.
          </p>
        )}
        {error && (
          <p role="alert" className="alert">
            {error}
          </p>
        )}
      </form>
    </section>
  );
}

/** The judge's average grade, or why there isn't one. */
export function Grade({ grade }: Readonly<{ grade: number | null }>) {
  if (grade === null) return <span className="muted not-yet">Not graded</span>;
  return <>{gradeScore(grade)}</>;
}

function EvaluationRow({
  evaluation,
}: Readonly<{ evaluation: EvaluationSummary }>) {
  const measures = evaluation.measures;
  return (
    <tr>
      <td>
        <a className="mono" href={`#/scoreboard/${evaluation.run_id}`}>
          {evaluation.run_id}
        </a>
        <span className="cell-note mono">
          {evaluation.model}, {evaluation.reasoning_effort}
        </span>
      </td>
      <td>
        <RunStatusChip status={evaluation.status} />
      </td>
      <td>
        {setName(evaluation)}
        <span className="cell-note">
          {evaluation.claim_count} copies, {evaluation.max_concurrency} at once
        </span>
      </td>
      <td className="number">
        {measures && percent(measures.decision_accuracy)}
      </td>
      <td className="number">{measures && percent(measures.accuracy)}</td>
      <td className="number">{measures && <Grade grade={measures.grade} />}</td>
      <td className="number">{measures && money(measures.mistake_cost)}</td>
      <td className="number">
        {measures && percent(measures.straight_through)}
      </td>
      <td className="number">{measures && cost(measures.cost_per_claim)}</td>
      <td className="number">{measures && cost(measures.judge_cost)}</td>
      <td className="number">
        {measures && duration(measures.seconds_per_claim)}
      </td>
      <td className="number">{duration(evaluation.seconds)}</td>
    </tr>
  );
}

function Evaluations() {
  const { data: evaluations, failed } = useData(api.evaluations, true);

  return (
    <section className="panel" aria-labelledby="evaluations">
      <h2 id="evaluations">Evaluations</h2>
      {failed && (
        <Problem>
          The evaluations can't be loaded right now. Check that the backend is
          running; the page keeps trying.
        </Problem>
      )}
      {!evaluations && !failed && <Loading>Loading the evaluations</Loading>}
      {evaluations?.length === 0 && (
        <Empty>
          No evaluation yet. Start one above, and it shows here as its claims
          are worked.
        </Empty>
      )}
      {evaluations && evaluations.length > 0 && (
        <div className="table-scroll">
          <table className="scores">
            <thead>
              <tr>
                <th scope="col">Evaluation</th>
                <th scope="col">State</th>
                <th scope="col">Claims</th>
                <th scope="col" className="number">
                  Decisions right
                </th>
                <th scope="col" className="number">
                  Right with the payout
                </th>
                <th scope="col" className="number">
                  Grade
                </th>
                <th scope="col" className="number">
                  Cost of mistakes
                </th>
                <th scope="col" className="number">
                  Straight through
                </th>
                <th scope="col" className="number">
                  Model cost per claim
                </th>
                <th scope="col" className="number">
                  Judge's cost
                </th>
                <th scope="col" className="number">
                  Time per claim
                </th>
                <th scope="col" className="number">
                  Run time
                </th>
              </tr>
            </thead>
            <tbody>
              {evaluations.map((evaluation) => (
                <EvaluationRow
                  key={evaluation.run_id}
                  evaluation={evaluation}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function ScoreboardPage() {
  return (
    <>
      <PageHeader
        title="Scoreboard"
        intro="How the claim agent decides against our handlers' own decisions. An evaluation works copies of the evaluation set or the held-out set, and nothing it decides is paid."
      />
      <EvaluationForm />
      <Evaluations />
    </>
  );
}
