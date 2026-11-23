import { api } from "./api";
import { useData } from "./useData";

export function InstructionsPage() {
  const { data, failed } = useData(api.instructions, false);

  return (
    <>
      <h1>The agent's instructions</h1>
      <p className="muted">
        These are the agent's instructions, exactly as it receives them, and
        they're read only. When it works a claim, it has the contents of the
        policy wording and the claims manual, and reads the sections it needs.
      </p>
      {failed && (
        <p role="alert" className="alert">
          The instructions can't be loaded right now.
        </p>
      )}
      {data?.map((part) => (
        <section
          key={part.name}
          className="panel"
          aria-labelledby={`instructions-${part.name}`}
        >
          <h2 id={`instructions-${part.name}`}>{part.title}</h2>
          <pre className="instructions">{part.text}</pre>
        </section>
      ))}
    </>
  );
}
