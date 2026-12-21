import { useState } from "react";
import { api, type Round } from "./api";
import { ConfirmDialog } from "./ConfirmDialog";
import { money } from "./format";
import { useHandler } from "./handler";
import { Empty, Loading, PageHeader, Problem } from "./Page";
import { RecipeVersions } from "./RecipeVersions";
import { RoundProposal } from "./RoundProposal";
import { isOpen, stage } from "./rounds";
import { Meter, RoundDetail } from "./RoundDetail";
import { RoundsPanel } from "./RoundsPanel";
import { useData } from "./useData";
import { VersionChart } from "./VersionChart";

/** The round that's open, in full: where it has got to, and the proposal
 * waiting for a handler. */
function OpenRound({
  round,
  canDecide,
}: Readonly<{ round: Round; canDecide: boolean }>) {
  const evaluating =
    round.stage === "first_evaluations" || round.stage === "evaluations";
  return (
    <RoundDetail
      round={round}
      progress={
        <>
          <p className="stage" role="status">
            {stage(round)}
          </p>
          {evaluating && (
            <Meter
              label="Evaluations run"
              value={round.progress ?? 0}
              max={3}
            />
          )}
        </>
      }
    >
      <RoundProposal round={round} canDecide={canDecide} />
    </RoundDetail>
  );
}

function Actions({
  open,
  canAct,
  limit,
}: Readonly<{ open?: Round; canAct: boolean; limit?: number }>) {
  const [confirming, setConfirming] = useState<"start" | "stop">();
  const close = () => {
    setConfirming(undefined);
  };
  return (
    <>
      {open ? (
        <button
          type="button"
          className="secondary"
          disabled={!canAct}
          onClick={() => {
            setConfirming("stop");
          }}
        >
          Stop round {open.number}
        </button>
      ) : (
        <button
          type="button"
          className="primary"
          disabled={!canAct}
          onClick={() => {
            setConfirming("start");
          }}
        >
          Start a round
        </button>
      )}
      {confirming === "start" && (
        <ConfirmDialog
          title="Start a round?"
          confirmLabel="Start the round"
          onConfirm={api.startRound}
          onClose={close}
        >
          <p>
            The improver works to the settings as they stand now, and the round
            can spend up to {limit === undefined ? "its limit" : money(limit)}{" "}
            on the improver, its evaluations and the judge. Nothing changes
            until you approve it.
          </p>
        </ConfirmDialog>
      )}
      {confirming === "stop" && open && (
        <ConfirmDialog
          title={`Stop round ${String(open.number)}?`}
          confirmLabel="Stop the round"
          onConfirm={() => api.stopRound(open.round_id)}
          onClose={close}
        >
          <p>
            The round stops at the improver's next step, and no new claim starts
            in its evaluations. A version it's trying without a verdict yet is
            rolled back, so version {open.current_version} stays current.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

/** Where the rounds stand: loading, a problem, the open round, or none yet. */
function RoundsState({
  rounds,
  failed,
  canAct,
}: Readonly<{ rounds?: Round[]; failed: boolean; canAct: boolean }>) {
  if (failed)
    return (
      <Problem>
        The rounds can't be loaded right now. The page keeps trying.
      </Problem>
    );
  if (!rounds) return <Loading>Loading the rounds</Loading>;
  const open = rounds.find(isOpen);
  if (open) return <OpenRound round={open} canDecide={canAct} />;
  if (rounds.length) return null;
  return (
    <section className="panel" aria-labelledby="no-rounds">
      <h2 id="no-rounds">No rounds yet</h2>
      <Empty>
        Starting a round gives the current version its held-out scores if it
        needs them. Then the improver proposes a change, which waits here for a
        senior handler to approve or reject, and an approved change is evaluated
        and kept or rolled back.
      </Empty>
    </section>
  );
}

export function ImprovementPage({ selected }: Readonly<{ selected?: string }>) {
  const handler = useHandler();
  const canAct = handler?.can_approve_over_limit ?? false;
  const { data: rounds, failed } = useData(api.rounds, true);
  const { data: versions } = useData(api.versions, true);
  const { data: recipes } = useData(api.recipes, true);
  const { data: settings } = useData(api.settings, false);

  return (
    <>
      <PageHeader
        title="Improvement"
        intro="In each round the improver reads how the claim agent is doing and proposes a change to its configuration. A senior handler approves or rejects each proposal, and a version becomes current only if it does better on the held-out claims by our rule."
        actions={
          rounds && (
            <Actions
              open={rounds.find(isOpen)}
              canAct={canAct}
              limit={settings?.values.round_spending_limit}
            />
          )
        }
      />
      {!canAct && handler && (
        <p className="notice">
          You can see the rounds, but only a handler who can sign off payouts
          over the limit can start or stop a round, or approve or reject a
          proposal, and {handler.name} can't.
        </p>
      )}
      <RoundsState rounds={rounds} failed={failed} canAct={canAct} />
      {versions && (
        <section className="panel" aria-labelledby="chart">
          <h2 id="chart">Held-out scores by version</h2>
          <VersionChart
            versions={versions}
            objectives={settings?.values.objectives}
          />
        </section>
      )}
      {rounds && rounds.length > 0 && (
        <RoundsPanel rounds={rounds} selected={selected} />
      )}
      {recipes && <RecipeVersions recipes={recipes} />}
    </>
  );
}
