import { type SyntheticEvent, useState } from "react";
import { signIn } from "./supabase";

export function SignInPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  const submit = (event: SyntheticEvent) => {
    event.preventDefault();
    setSending(true);
    setError("");
    signIn(email.trim(), password).catch((reason: unknown) => {
      setError(reason instanceof Error ? reason.message : "Sign-in failed.");
      setSending(false);
    });
  };

  return (
    <main className="sign-in">
      <section className="panel" aria-labelledby="sign-in">
        <p className="brand">
          UnderCover <span className="tagline">Claims, straight through</span>
        </p>
        <h1 id="sign-in">Sign in</h1>
        <p className="muted">
          Sign in with your work email address. Your team lead sets up accounts.
        </p>
        <form className="stack" onSubmit={submit}>
          <label htmlFor="email">Email address</label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
            }}
          />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => {
              setPassword(event.target.value);
            }}
          />
          <button
            type="submit"
            className="primary"
            disabled={sending || !email || !password}
          >
            {sending ? "Signing in" : "Sign in"}
          </button>
          {error && (
            <p role="alert" className="alert">
              {error}
            </p>
          )}
        </form>
      </section>
    </main>
  );
}
