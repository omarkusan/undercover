import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import type { SignedInHandler } from "./api";
import { HandlerContext } from "./handler";
import { dana } from "./testing";

/** Render a page as the signed-in dashboard does, for a handler: Dana by default. */
export function renderSignedIn(
  page: ReactNode,
  handler: SignedInHandler = dana,
) {
  return render(<HandlerContext value={handler}>{page}</HandlerContext>);
}
