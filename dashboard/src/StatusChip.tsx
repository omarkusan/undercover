import type { ClaimStatus, RunStatus } from "./api";
import { statusLabels } from "./format";

export function StatusChip({ status }: Readonly<{ status: ClaimStatus }>) {
  return (
    <span className={`status status-${status}`}>{statusLabels[status]}</span>
  );
}

const runLabels: Record<RunStatus, string> = {
  running: "Running",
  finished: "Finished",
  stopped: "Stopped",
};

// Runs share the claim states' colors.
const runColors: Record<RunStatus, ClaimStatus> = {
  running: "in_progress",
  finished: "decided",
  stopped: "left_for_handler",
};

export function RunStatusChip({ status }: Readonly<{ status: RunStatus }>) {
  return (
    <span className={`status status-${runColors[status]}`}>
      {runLabels[status]}
    </span>
  );
}
