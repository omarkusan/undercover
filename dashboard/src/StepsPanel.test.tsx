import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { StepsPanel } from "./StepsPanel";

afterEach(cleanup);

it("shows the agent's bold text in bold, not as asterisks", () => {
  render(
    <StepsPanel
      steps={[
        {
          step_id: 1,
          thread_id: "thread-1",
          kind: "message",
          text: "Claim CLM-1001 is approved for **$420.00**. The receipts support it.",
          created_at: "2026-12-21T09:45:24+00:00",
        },
      ]}
    />,
  );
  const bold = screen.getByText("$420.00");
  expect(bold.tagName).toBe("STRONG");
  expect(bold.parentElement?.textContent).toBe(
    "Claim CLM-1001 is approved for $420.00. The receipts support it.",
  );
});
