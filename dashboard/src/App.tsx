import { useEffect, useState, useSyncExternalStore } from "react";
import { api, Refusal } from "./api";
import { ClaimPage } from "./ClaimPage";
import { EvaluationPage } from "./EvaluationPage";
import { ConfigurationPage } from "./ConfigurationPage";
import { ImprovementPage } from "./ImprovementPage";
import { QueuePage } from "./QueuePage";
import { ScoreboardPage } from "./ScoreboardPage";
import { SettingsPage } from "./SettingsPage";
import { HandlerContext } from "./handler";
import { ProfileMenu, SETTINGS, SignOutButton } from "./ProfileMenu";
import { SignInPage } from "./SignInPage";
import { onSignInChange } from "./supabase";
import { useData } from "./useData";

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => {
    window.removeEventListener("hashchange", onChange);
  };
}

function useHash() {
  return useSyncExternalStore(subscribe, () => window.location.hash);
}

function Page({ hash }: Readonly<{ hash: string }>) {
  const claim = /^#\/claims\/([\w-]+)$/.exec(hash);
  if (claim) return <ClaimPage key={claim[1]} claimId={claim[1]} />;
  const evaluation = /^#\/scoreboard\/([\w-]+)$/.exec(hash);
  if (evaluation)
    return <EvaluationPage key={evaluation[1]} runId={evaluation[1]} />;
  if (hash === "#/scoreboard") return <ScoreboardPage />;
  const version = /^#\/configuration(?:\/(\d+))?$/.exec(hash);
  if (version)
    return (
      <ConfigurationPage
        selected={version[1] ? Number(version[1]) : undefined}
      />
    );
  const round = /^#\/improvement(?:\/([\w-]+))?$/.exec(hash);
  if (round) return <ImprovementPage selected={round[1]} />;
  if (hash === SETTINGS) return <SettingsPage />;
  return <QueuePage />;
}

const SECTIONS = [
  ["#/", "Queue"],
  ["#/scoreboard", "Scoreboard"],
  ["#/improvement", "Improvement"],
  ["#/configuration", "Configuration"],
] as const;

/** The section of the dashboard a page belongs to, for the navigation and the
 * profile menu, which holds the settings. */
function section(hash: string): string {
  if (hash === SETTINGS) return SETTINGS;
  const found = SECTIONS.find(
    ([href]) => href !== "#/" && hash.startsWith(href),
  );
  return found ? found[0] : "#/";
}

function NavLink({
  href,
  current,
  children,
}: Readonly<{ href: string; current: boolean; children: string }>) {
  return (
    <a href={href} aria-current={current ? "page" : undefined}>
      {children}
    </a>
  );
}

/** The signed-in email address, null when signed out, or undefined until known. */
function useSignedInEmail() {
  const [email, setEmail] = useState<string | null>();
  useEffect(() => onSignInChange(setEmail), []);
  return email;
}

function Dashboard() {
  const hash = useHash();
  const on = section(hash);
  const { data: handler, failed, error } = useData(api.me, false);

  if (failed) {
    return (
      <main className="sign-in">
        <section className="panel" aria-labelledby="no-dashboard">
          <h1 id="no-dashboard">The dashboard can't open</h1>
          <p role="alert" className="alert">
            {error instanceof Refusal
              ? error.message
              : "The backend can't be reached. Start it with npm run dev, then reload this page."}
          </p>
          <SignOutButton />
        </section>
      </main>
    );
  }
  if (!handler) return <p className="muted loading">Loading</p>;

  return (
    <HandlerContext value={handler}>
      <header className="masthead">
        <a className="brand" href="#/">
          UnderCover <span className="tagline">Claims, straight through</span>
        </a>
        <nav aria-label="Main">
          {SECTIONS.map(([href, label]) => (
            <NavLink key={href} href={href} current={on === href}>
              {label}
            </NavLink>
          ))}
        </nav>
        <ProfileMenu handler={handler} current={on === SETTINGS} />
      </header>
      <main>
        <Page hash={hash} />
      </main>
    </HandlerContext>
  );
}

export function App() {
  const email = useSignedInEmail();
  if (email === undefined) return null;
  if (email === null) return <SignInPage />;
  return <Dashboard key={email} />;
}
