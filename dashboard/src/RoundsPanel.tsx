import type { Round, VersionScores } from "./api";
import { cost, gradeScore, percent } from "./format";
import { RoundDetail, RoundStatusChip, VerdictChip } from "./RoundDetail";
import { isOpen } from "./rounds";

type Scored = "accuracy" | "grade";

function score(scores: VersionScores | null, measure: Scored): string {
  if (!scores) return "None";
  if (measure === "accuracy") return percent(scores.accuracy);
  return scores.grade === null ? "No grade" : gradeScore(scores.grade);
}

/** A held-out measure before and after a round, such as 72% → 84%. */
function BeforeAfter({
  round,
  measure,
}: Readonly<{ round: Round; measure: Scored }>) {
  if (isOpen(round)) return <span className="muted">Not yet</span>;
  if (!round.held_out_after)
    return (
      <span className="muted">{score(round.held_out_before, measure)}</span>
    );
  return (
    <>
      {score(round.held_out_before, measure)} →{" "}
      {score(round.held_out_after, measure)}
    </>
  );
}

/** The rounds so far, newest first, and the one chosen in full: by default the
 * newest that isn't open. */
export function RoundsPanel({
  rounds,
  selected,
}: Readonly<{ rounds: Round[]; selected?: string }>) {
  // The open round has a panel of its own above, so it isn't shown again here.
  const shown =
    rounds.find((round) => round.round_id === selected) ??
    rounds.find((round) => !isOpen(round));
  return (
    <>
      <section className="panel" aria-labelledby="rounds">
        <h2 id="rounds">Rounds</h2>
        <div className="table-scroll">
          <table aria-label="Rounds so far">
            <thead>
              <tr>
                <th scope="col">Round</th>
                <th scope="col">Status</th>
                <th scope="col">Recipe</th>
                <th scope="col">Version tried</th>
                <th scope="col" className="number">
                  Held-out accuracy
                </th>
                <th scope="col" className="number">
                  Held-out grade
                </th>
                <th scope="col">Verdict</th>
                <th scope="col" className="number">
                  Cost
                </th>
              </tr>
            </thead>
            <tbody>
              {rounds.map((round) => (
                <tr
                  key={round.round_id}
                  aria-current={round === shown ? "true" : undefined}
                >
                  <td className="mono">
                    <a href={`#/improvement/${round.round_id}`}>
                      Round {round.number}
                    </a>
                  </td>
                  <td>
                    <RoundStatusChip round={round} />
                  </td>
                  <td className="mono">{round.recipe_version}</td>
                  <td className="mono">{round.version_tried ?? "None"}</td>
                  <td className="number">
                    <BeforeAfter round={round} measure="accuracy" />
                  </td>
                  <td className="number">
                    <BeforeAfter round={round} measure="grade" />
                  </td>
                  <td>
                    <VerdictChip round={round} />
                  </td>
                  <td className="number">{cost(round.spent)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {shown && !isOpen(shown) && (
        <RoundDetail key={shown.round_id} round={shown} />
      )}
    </>
  );
}
