// The dashboard's only Supabase client: handlers sign in to Supabase Auth with
// their email address and password. There's no sign-up.
import { createClient } from "@supabase/supabase-js";

const client = createClient(
  import.meta.env.VITE_SUPABASE_URL,
  import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY,
);

export async function signIn(email: string, password: string): Promise<void> {
  const { error } = await client.auth.signInWithPassword({ email, password });
  if (error) {
    throw new Error(
      error.code === "invalid_credentials"
        ? "That email address and password don't match. Please try again."
        : error.message,
    );
  }
}

export async function signOut(): Promise<void> {
  await client.auth.signOut();
}

/** The signed-in session's access token, for the backend, or null. */
export async function accessToken(): Promise<string | null> {
  const { data } = await client.auth.getSession();
  return data.session?.access_token ?? null;
}

/** Call back with the signed-in email address, or null, now and on each change. */
export function onSignInChange(
  callback: (email: string | null) => void,
): () => void {
  const { data } = client.auth.onAuthStateChange((_event, session) => {
    callback(session?.user.email ?? null);
  });
  return () => {
    data.subscription.unsubscribe();
  };
}
