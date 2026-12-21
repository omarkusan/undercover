import { type SyntheticEvent, useState } from "react";
import { api, type Claim } from "./api";
import { dateTime, decisionLabels, money } from "./format";
import { useHandler } from "./handler";
import { useData } from "./useData";

type OnSignedOff = (claim: Claim) => void;

function SignOffForm({
  claim,
  onSignedOff,
}: Readonly<{ claim: Claim; onSignedOff: OnSignedOff }>) {
  const handler = useHandler();
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  if (!handler?.can_approve_over_limit) {
    return (
      <p className="notice">
        {handler?.name ?? "You"} can't sign off payouts over the limit, so a
        senior handler needs to sign this one off.
      </p>
    );
  }

  const submit = (event: SyntheticEvent) => {
    event.preventDefault();
    setSending(true);
    void api
      .signOff(claim.claim_id)
      .then(onSignedOff, (reason: unknown) => {
        setError(
          reason instanceof Error ? reason.message : "The sign-off failed.",
        );
      })
      .finally(() => {
        setSending(false);
      });
  };

  return (
    <form className="sign-off" onSubmit={submit}>
      <button type="submit" className="primary" disabled={sending}>
        Sign off {money(claim.payout ?? 0)}
      </button>
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
    </form>
  );
}

function Payment({
  claim,
  onSignedOff,
}: Readonly<{ claim: Claim; onSignedOff: OnSignedOff }>) {
  const { data: handlers } = useData(api.handlers, false);
  const signedOffBy = handlers?.find(
    (handler) => handler.handler_id === claim.signed_off_by,
  );

  const signOff = claim.signed_off_by !== null &&
    claim.signed_off_at !== null && (
      <>
        Signed off by {signedOffBy?.name ?? claim.signed_off_by} on{" "}
        <span className="mono">{dateTime(claim.signed_off_at)}</span>.
      </>
    );

  if (claim.paid_amount !== null && claim.paid_at !== null) {
    return (
      <div className="payment">
        <p>
          Paid <span className="mono">{money(claim.paid_amount)}</span> on{" "}
          <span className="mono">{dateTime(claim.paid_at)}</span>.
        </p>
        {signOff && <p>{signOff}</p>}
      </div>
    );
  }
  if (signOff) {
    return (
      <div className="payment">
        <p>{signOff} The agent is picking the claim back up to pay it.</p>
      </div>
    );
  }
  if (claim.status === "waiting_for_sign_off") {
    return (
      <div className="payment">
        <p>
          The payment of{" "}
          <span className="mono">{money(claim.payout ?? 0)}</span> waits for a
          handler's sign-off.
        </p>
        <SignOffForm claim={claim} onSignedOff={onSignedOff} />
      </div>
    );
  }
  return (
    <p className="payment muted">
      {claim.decision === "approve" ? "Not paid yet." : "No payment."}
    </p>
  );
}

function noDecision(claim: Claim): string {
  if (claim.status === "in_progress")
    return "The agent is working on this claim.";
  if (claim.status === "left_for_handler")
    return `The agent couldn't finish this claim in ${String(claim.attempts)} attempts, so it's left for a handler. Its steps say what went wrong.`;
  if (claim.attempts > 0)
    return "The agent's last attempt on this claim failed, so it's back in the queue for another try.";
  return "The agent hasn't worked on this claim yet.";
}

export function DecisionPanel({
  claim,
  onSignedOff,
}: Readonly<{ claim: Claim; onSignedOff: OnSignedOff }>) {
  return (
    <section className="panel" aria-labelledby="decision">
      <h2 id="decision">The agent's decision</h2>
      {claim.decision === null ? (
        <p className="muted">{noDecision(claim)}</p>
      ) : (
        <>
          <dl className="facts">
            <div>
              <dt>Decision</dt>
              <dd className="decision">{decisionLabels[claim.decision]}</dd>
            </div>
            <div>
              <dt>Payout</dt>
              <dd className="mono">{money(claim.payout ?? 0)}</dd>
            </div>
            <div>
              <dt>Policy section</dt>
              <dd>{claim.policy_section}</dd>
            </div>
          </dl>
          <p className="prose">{claim.reasons}</p>
          {claim.evaluation_id && claim.status === "waiting_for_sign_off" ? (
            <p className="payment muted">
              Held for sign-off, which counts as finished in an evaluation.
              Nothing will be paid.
            </p>
          ) : (
            <Payment claim={claim} onSignedOff={onSignedOff} />
          )}
        </>
      )}
    </section>
  );
}
