import { MAX_CLAIM_AGENTS } from "./runs";

/** The field for N, the number of claim agents at once, from 1 to 25. */
export function ClaimAgents({
  value,
  onChange,
}: Readonly<{ value: number; onChange: (claimAgents: number) => void }>) {
  return (
    <span className="field-pair">
      <label htmlFor="claim-agents">Claim agents at once</label>
      <input
        id="claim-agents"
        type="number"
        min={1}
        max={MAX_CLAIM_AGENTS}
        step={1}
        value={Number.isNaN(value) ? "" : value}
        onChange={(event) => {
          onChange(event.target.valueAsNumber);
        }}
      />
    </span>
  );
}
