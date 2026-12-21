import { useId, useState } from "react";
import { api, type Round } from "./api";
import { ConfirmDialog } from "./ConfirmDialog";
import { Diff } from "./Diff";
import { words } from "./format";
import { ModelChange } from "./ModelChange";
import { Problem } from "./Page";

function RejectDialog({
  round,
  onClose,
}: Readonly<{ round: Round; onClose: () => void }>) {
  const [reason, setReason] = useState("");
  const id = useId();
  return (
    <ConfirmDialog
      title="Reject this proposal?"
      confirmLabel="Reject"
      canConfirm={reason.trim() !== ""}
      onConfirm={() => api.rejectProposal(round.round_id, reason.trim())}
      onClose={onClose}
    >
      <p>
        The improver receives your reason and may propose again. Nothing is
        saved.
      </p>
      <label className="field stacked" htmlFor={id}>
        <span>Why you're rejecting it</span>
        <textarea
          id={id}
          rows={4}
          value={reason}
          onChange={(event) => {
            setReason(event.target.value);
          }}
        />
      </label>
    </ConfirmDialog>
  );
}

function approval(round: Round): string {
  if (round.proposal?.kind === "recipe")
    return "The new recipe is saved, and the next round follows it.";
  return `The change is saved as a new version and evaluated once on the evaluation set and twice on the held-out set. Version ${String(round.current_version)} stays current unless our rule keeps the new one.`;
}

/** The improver's proposal, waiting for a senior handler to approve or reject. */
export function RoundProposal({
  round,
  canDecide,
}: Readonly<{ round: Round; canDecide: boolean }>) {
  const [deciding, setDeciding] = useState<"approve" | "reject">();
  const { proposal } = round;
  if (!proposal) return null;
  const change = proposal.kind === "change";
  const title = change ? "The proposed change" : "The proposed recipe";

  return (
    <section className="proposal" aria-labelledby="proposal">
      <div className="proposal-title">
        <h3 id="proposal">{title}</h3>
        <div className="page-actions">
          <button
            type="button"
            className="secondary"
            disabled={!canDecide}
            onClick={() => {
              setDeciding("reject");
            }}
          >
            Reject
          </button>
          <button
            type="button"
            className="primary"
            disabled={!canDecide}
            onClick={() => {
              setDeciding("approve");
            }}
          >
            Approve
          </button>
        </div>
      </div>
      <h4>The improver's reason</h4>
      <p className="prose">{proposal.reason}</p>
      {change ? (
        <>
          {!proposal.allowed && (
            <Problem>
              {proposal.model} at {words(proposal.reasoning_effort)} isn't one
              of the models allowed, so it can't be approved.
            </Problem>
          )}
          <ModelChange before={proposal.before} after={proposal} />
          <Diff
            lines={proposal.diff}
            label={`Changes to the instructions from version ${String(proposal.before.number)}`}
          />
        </>
      ) : (
        <Diff
          lines={proposal.diff}
          label={`Changes to recipe version ${String(proposal.before.number)}`}
        />
      )}
      {deciding === "approve" && (
        <ConfirmDialog
          title={change ? "Approve this change?" : "Approve this recipe?"}
          confirmLabel="Approve"
          onConfirm={() => api.approveProposal(round.round_id)}
          onClose={() => {
            setDeciding(undefined);
          }}
        >
          <p>{approval(round)}</p>
        </ConfirmDialog>
      )}
      {deciding === "reject" && (
        <RejectDialog
          round={round}
          onClose={() => {
            setDeciding(undefined);
          }}
        />
      )}
    </section>
  );
}
