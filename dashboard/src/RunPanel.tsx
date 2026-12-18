import type { Dispatch, RunClaim, RunSummary } from "./api";
import { api } from "./api";
import {
  cost,
  dateTime,
  decisionLabels,
  duration,
  money,
  time,
} from "./format";
import { RunStatusChip, StatusChip } from "./StatusChip";
import { useData } from "./useData";

function ClaimLinks({ claimIds }: Readonly<{ claimIds: string[] }>) {
  return claimIds.map((claimId, index) => (
    <span key={claimId}>
      {index > 0 && ", "}
      <a className="mono" href={`#/claims/${claimId}`}>
        {claimId}
      </a>
    </span>
  ));
}

function Summary({ summary }: Readonly<{ summary: RunSummary }>) {
  const waiting = summary.waiting_for_sign_off;
  return (
    <div className="run-summary">
      <h3>Summary</h3>
      <ul>
        <li>
          {summary.approved} approved, {summary.declined} declined and{" "}
          {summary.referred} referred.
        </li>
        {waiting.length > 0 && (
          <li>
            Waiting for a sign-off:{" "}
            {waiting.map((payout, index) => (
              <span key={payout.claim_id}>
                {index > 0 && ", "}
                <a className="mono" href={`#/claims/${payout.claim_id}`}>
                  {payout.claim_id}
                </a>{" "}
                (<span className="mono">{money(payout.payout)}</span>)
              </span>
            ))}
            .
          </li>
        )}
        {summary.left_for_handler.length > 0 && (
          <li>
            Left for a handler:{" "}
            <ClaimLinks claimIds={summary.left_for_handler} />.
          </li>
        )}
        {summary.in_progress.length > 0 && (
          <li>
            Still in progress: <ClaimLinks claimIds={summary.in_progress} />.
            The next dispatch carries{" "}
            {summary.in_progress.length === 1 ? "it" : "them"} on.
          </li>
        )}
      </ul>
    </div>
  );
}

export function RunClaims({ claims }: Readonly<{ claims: RunClaim[] }>) {
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">Claim</th>
            <th scope="col">Customer</th>
            <th scope="col">State</th>
            <th scope="col">Decision</th>
            <th scope="col" className="number">
              Payout
            </th>
            <th scope="col">Started</th>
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
            <tr key={claim.claim_id}>
              <td className="mono">
                <a href={`#/claims/${claim.claim_id}`}>{claim.claim_id}</a>
              </td>
              <td>{claim.customer_name}</td>
              <td>
                <StatusChip status={claim.status} />
              </td>
              <td>{claim.decision && decisionLabels[claim.decision]}</td>
              <td className="number">
                {claim.payout !== null && money(claim.payout)}
              </td>
              <td className="mono">
                {claim.started_at && time(claim.started_at)}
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

function DispatchDetails({ dispatch }: Readonly<{ dispatch: Dispatch }>) {
  return (
    <>
      <p className="run-meta muted">
        <RunStatusChip status={dispatch.status} />
        <span className="mono">{dispatch.run_id}</span>
        <span>
          Started{" "}
          <time className="mono" dateTime={dispatch.started_at}>
            {dateTime(dispatch.started_at)}
          </time>
        </span>
      </p>
      <dl className="facts run-facts">
        <div>
          <dt>Claim agents at once</dt>
          <dd className="mono">{dispatch.max_concurrency}</dd>
        </div>
        <div>
          <dt>Model cost</dt>
          <dd className="mono">{cost(dispatch.cost)}</dd>
        </div>
        <div>
          <dt>Time</dt>
          <dd className="mono">{duration(dispatch.seconds)}</dd>
        </div>
        <div>
          <dt>Agents' time added up</dt>
          <dd className="mono">{duration(dispatch.agent_seconds)}</dd>
        </div>
      </dl>
      {dispatch.claims.length === 0 ? (
        <p className="muted">There were no claims to work.</p>
      ) : (
        <RunClaims claims={dispatch.claims} />
      )}
      {dispatch.summary && <Summary summary={dispatch.summary} />}
    </>
  );
}

export function RunPanel() {
  const { data: dispatch } = useData(api.latestDispatch, true);

  return (
    <section className="panel" aria-labelledby="latest-dispatch">
      <h2 id="latest-dispatch">The latest dispatch</h2>
      {dispatch === null && <p className="muted">No dispatch yet.</p>}
      {dispatch && <DispatchDetails dispatch={dispatch} />}
    </section>
  );
}
