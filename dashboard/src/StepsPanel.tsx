import type { Step } from "./api";
import { reading, time } from "./format";

const FOLD_AFTER = 160;

const kindLabels: Record<Step["kind"], string> = {
  tool_call: "Tool call",
  tool_result: "Result",
  reading: "Read",
  message: "Agent",
  problem: "Problem",
};

function Reading({ text }: Readonly<{ text: string }>) {
  const [title, section] = reading(text);
  return (
    <details>
      <summary>{title}</summary>
      <pre className="reading">{section}</pre>
    </details>
  );
}

function StepText({ step }: Readonly<{ step: Step }>) {
  if (step.kind === "message") return <p className="prose">{step.text}</p>;
  if (step.kind === "problem")
    return <p className="prose problem">{step.text}</p>;
  if (step.kind === "reading") return <Reading text={step.text} />;
  if (step.text.length <= FOLD_AFTER)
    return <p className="mono">{step.text}</p>;
  return (
    <details>
      <summary className="mono">{step.text.slice(0, FOLD_AFTER)}…</summary>
      <pre>{step.text}</pre>
    </details>
  );
}

export function StepsPanel({ steps }: Readonly<{ steps: Step[] }>) {
  return (
    <section className="panel" aria-labelledby="steps">
      <h2 id="steps">The agent's steps</h2>
      {steps.length === 0 ? (
        <p className="muted">No steps yet.</p>
      ) : (
        <ol className="steps">
          {steps.map((step) => (
            <li key={step.step_id}>
              <div className="step-meta">
                <span className="step-kind">{kindLabels[step.kind]}</span>
                <time className="mono muted" dateTime={step.created_at}>
                  {time(step.created_at)}
                </time>
              </div>
              <StepText step={step} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

export function ReadingsPanel({ steps }: Readonly<{ steps: Step[] }>) {
  const readings = steps.filter((step) => step.kind === "reading");
  return (
    <section className="panel" aria-labelledby="readings">
      <h2 id="readings">What the agent read</h2>
      {readings.length === 0 ? (
        <p className="muted">Nothing yet.</p>
      ) : (
        <ul className="readings">
          {readings.map((step) => (
            <li key={step.step_id}>
              <Reading text={step.text} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
