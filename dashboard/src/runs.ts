export const MAX_CLAIM_AGENTS = 25;
export const FIRST_CLAIM_AGENTS = 3;

/** Whether N claim agents at once is a number a run can start with. */
export function validClaimAgents(claimAgents: number): boolean {
  return (
    Number.isInteger(claimAgents) &&
    claimAgents >= 1 &&
    claimAgents <= MAX_CLAIM_AGENTS
  );
}
