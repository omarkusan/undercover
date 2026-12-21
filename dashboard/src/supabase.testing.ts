// A stand-in for the dashboard's Supabase client in the unit tests, which never
// reach Supabase Auth. A test signs in with signInAs, or through the page with
// the password "the-password".
type Listener = (email: string | null) => void;

let email: string | null = null;
const listeners = new Set<Listener>();

function tell() {
  for (const listener of listeners) listener(email);
}

export function signInAs(handlerEmail: string | null) {
  email = handlerEmail;
  tell();
}

export function signIn(address: string, password: string): Promise<void> {
  if (password !== "the-password") {
    return Promise.reject(
      new Error(
        "That email address and password don't match. Please try again.",
      ),
    );
  }
  signInAs(address);
  return Promise.resolve();
}

export function signOut(): Promise<void> {
  signInAs(null);
  return Promise.resolve();
}

export function accessToken(): Promise<string | null> {
  return Promise.resolve(email && `token-for-${email}`);
}

export function onSignInChange(callback: Listener): () => void {
  listeners.add(callback);
  callback(email);
  return () => {
    listeners.delete(callback);
  };
}
