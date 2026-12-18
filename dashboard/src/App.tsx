import { useSyncExternalStore } from "react";
import { ClaimPage } from "./ClaimPage";
import { EvaluationPage } from "./EvaluationPage";
import { InstructionsPage } from "./InstructionsPage";
import { QueuePage } from "./QueuePage";
import { ScoreboardPage } from "./ScoreboardPage";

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
  if (hash === "#/instructions") return <InstructionsPage />;
  return <QueuePage />;
}

type Section = "queue" | "scoreboard" | "instructions";

function section(hash: string): Section {
  if (hash.startsWith("#/scoreboard")) return "scoreboard";
  if (hash === "#/instructions") return "instructions";
  return "queue";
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

export function App() {
  const hash = useHash();
  const on = section(hash);

  return (
    <>
      <header className="masthead">
        <a className="brand" href="#/">
          UnderCover <span className="tagline">Claims, straight through</span>
        </a>
        <nav aria-label="Main">
          <NavLink href="#/" current={on === "queue"}>
            Queue
          </NavLink>
          <NavLink href="#/scoreboard" current={on === "scoreboard"}>
            Scoreboard
          </NavLink>
          <NavLink href="#/instructions" current={on === "instructions"}>
            Instructions
          </NavLink>
        </nav>
      </header>
      <main>
        <Page hash={hash} />
      </main>
    </>
  );
}
