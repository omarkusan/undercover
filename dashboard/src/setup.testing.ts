import { vi } from "vitest";

vi.mock("./supabase", () => import("./supabase.testing"));
