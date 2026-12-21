interface Levers {
  model: string;
  reasoning_effort: string;
}

/** The model and reasoning effort before and after a change. */
export function ModelChange({
  before,
  after,
}: Readonly<{ before: Levers; after: Levers }>) {
  const levers = [
    ["Model", before.model, after.model],
    ["Reasoning effort", before.reasoning_effort, after.reasoning_effort],
  ];
  return (
    <dl className="facts">
      {levers.map(([name, was, now]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd className="mono">
            {was === now ? (
              <>
                {now} <span className="muted">(no change)</span>
              </>
            ) : (
              <>
                {was} → {now}
              </>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}
