import { type SyntheticEvent, useState } from "react";
import { api } from "./api";
import { ClaimAgents } from "./ClaimAgents";
import { FIRST_CLAIM_AGENTS, validClaimAgents } from "./runs";

export function DispatchPanel() {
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
      .startDispatch(claimAgents)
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
    <section className="panel" aria-labelledby="dispatch">
      <h2 id="dispatch">Dispatch</h2>
      <p className="muted panel-intro">
        A dispatch works every claim in progress and every waiting claim, oldest
        submitted first, with up to this many claim agents at once.
      </p>
      <form className="start-form" onSubmit={submit}>
        <ClaimAgents value={claimAgents} onChange={setClaimAgents} />
        <button
          type="submit"
          disabled={sending || !validClaimAgents(claimAgents)}
        >
          Start dispatch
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
