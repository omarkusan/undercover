import { afterEach, expect, it, vi } from "vitest";

const auth = vi.hoisted(() => ({
  signInWithPassword: vi.fn(),
  signOut: vi.fn(),
  getSession: vi.fn(),
  onAuthStateChange: vi.fn(),
}));

vi.unmock("./supabase");
vi.mock("@supabase/supabase-js", () => ({ createClient: () => ({ auth }) }));

const supabase = await import("./supabase");

afterEach(() => {
  vi.clearAllMocks();
});

it("signs in with the email address and password", async () => {
  auth.signInWithPassword.mockResolvedValue({ error: null });
  await supabase.signIn("dana.whitfield@undercover.example", "secret");
  expect(auth.signInWithPassword).toHaveBeenCalledWith({
    email: "dana.whitfield@undercover.example",
    password: "secret",
  });
});

it("says plainly when the password is wrong, and passes on other errors", async () => {
  auth.signInWithPassword.mockResolvedValue({
    error: {
      code: "invalid_credentials",
      message: "Invalid login credentials",
    },
  });
  await expect(supabase.signIn("a@b.example", "wrong")).rejects.toThrow(
    "That email address and password don't match. Please try again.",
  );
  auth.signInWithPassword.mockResolvedValue({
    error: { code: "over_request_rate_limit", message: "Too many requests" },
  });
  await expect(supabase.signIn("a@b.example", "wrong")).rejects.toThrow(
    "Too many requests",
  );
});

it("gives the session's access token, or null when signed out", async () => {
  auth.getSession.mockResolvedValue({
    data: { session: { access_token: "the-token" } },
  });
  expect(await supabase.accessToken()).toBe("the-token");
  auth.getSession.mockResolvedValue({ data: { session: null } });
  expect(await supabase.accessToken()).toBeNull();
});

it("tells the dashboard who is signed in, until it stops listening", async () => {
  const unsubscribe = vi.fn();
  auth.onAuthStateChange.mockReturnValue({
    data: { subscription: { unsubscribe } },
  });
  const seen: (string | null)[] = [];
  const stop = supabase.onSignInChange((email) => seen.push(email));
  const [[callback]] = auth.onAuthStateChange.mock.calls as [
    [(event: string, session: { user: { email: string } } | null) => void],
  ];
  callback("SIGNED_IN", {
    user: { email: "dana.whitfield@undercover.example" },
  });
  callback("SIGNED_OUT", null);
  expect(seen).toEqual(["dana.whitfield@undercover.example", null]);
  stop();
  expect(unsubscribe).toHaveBeenCalled();
  await supabase.signOut();
  expect(auth.signOut).toHaveBeenCalled();
});
