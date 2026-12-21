import { createContext, useContext } from "react";
import type { SignedInHandler } from "./api";

export const HandlerContext = createContext<SignedInHandler | null>(null);

/** The signed-in handler, or null outside the signed-in dashboard. */
export function useHandler(): SignedInHandler | null {
  return useContext(HandlerContext);
}
