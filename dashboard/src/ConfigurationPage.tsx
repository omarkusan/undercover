import { useCallback, useState } from "react";
import { api, type ConfigVersion } from "./api";
import { Diff } from "./Diff";
import { ModelChange } from "./ModelChange";
import { dateTime, gradeScore, percent, words } from "./format";
import { Empty, Loading, PageHeader, Problem } from "./Page";
import { Chip, type Tone } from "./StatusChip";
import { useData } from "./useData";

function versionStatus(version: ConfigVersion): [Tone, string] {
  if (version.current) return ["green", "Current"];
  if (version.kept === null) return ["yellow", "Being tried"];
  return version.kept ? ["blue", "Kept"] : ["red", "Rolled back"];
}

export function VersionChip({ version }: Readonly<{ version: ConfigVersion }>) {
  const [tone, label] = versionStatus(version);
  return <Chip tone={tone}>{label}</Chip>;
}

/** The round a version came from, named as the Improvement page names it. */
function RoundLink({ version }: Readonly<{ version: ConfigVersion }>) {
  return (
    <a href={`#/improvement/${version.round_id ?? ""}`}>
      {version.round_number === null
        ? version.round_id
        : `Round ${String(version.round_number)}`}
    </a>
  );
}

function HeldOut({
  version,
  measure,
}: Readonly<{ version: ConfigVersion; measure: "accuracy" | "grade" }>) {
  const scores = version.scores?.held_out;
  if (!scores) return <span className="muted not-yet">No scores yet</span>;
  if (measure === "accuracy") return <>{percent(scores.accuracy)}</>;
  return <>{scores.grade === null ? "No grade" : gradeScore(scores.grade)}</>;
}

function AgentInstructions({ number }: Readonly<{ number: number }>) {
  const load = useCallback(() => api.agentVersion(number), [number]);
  const { data, failed } = useData(load, false);
  if (failed)
    return (
      <Problem>The instructions can't be loaded. Open them again.</Problem>
    );
  if (!data) return <Loading>Loading the instructions</Loading>;
  return <pre className="instructions">{data.instructions}</pre>;
}

function VersionDetail({ version }: Readonly<{ version: ConfigVersion }>) {
  const [showInstructions, setShowInstructions] = useState(false);
  const { before } = version;

  return (
    <section className="panel" aria-labelledby="version-detail">
      <div className="panel-title">
        <h2 id="version-detail">Version {version.number}</h2>
        <VersionChip version={version} />
      </div>
      <dl className="facts">
        <div>
          <dt>Proposed by</dt>
          <dd>{words(version.proposed_by)}</dd>
        </div>
        <div>
          <dt>Approved by</dt>
          <dd>{version.approved_by ?? "Set up with the records"}</dd>
        </div>
        <div>
          <dt>Created</dt>
          <dd className="mono">{dateTime(version.created_at)}</dd>
        </div>
        {version.round_id && (
          <div>
            <dt>Round</dt>
            <dd className="mono">
              <RoundLink version={version} />
            </dd>
          </div>
        )}
      </dl>
      <h3>The reason</h3>
      <p className="prose">{version.reason}</p>
      {before ? (
        <>
          <h3>What changed from version {before.number}</h3>
          <ModelChange before={before} after={version} />
          <Diff
            lines={version.diff}
            label={`Changes to the instructions in version ${String(version.number)}`}
          />
        </>
      ) : (
        <p className="muted">
          The first version, set up when the records were seeded.
        </p>
      )}
      <details
        className="instructions-details"
        onToggle={(event) => {
          setShowInstructions(event.currentTarget.open);
        }}
      >
        <summary>The instructions as the claim agent receives them</summary>
        {showInstructions && <AgentInstructions number={version.number} />}
      </details>
    </section>
  );
}

export function ConfigurationPage({
  selected,
}: Readonly<{ selected?: number }>) {
  const { data: versions, failed } = useData(api.versions, true);
  const current = versions?.find((version) => version.current);
  const shown =
    versions?.find((version) => version.number === selected) ?? current;

  return (
    <>
      <PageHeader
        title="Configuration"
        intro="The claim agent works from one version of its configuration: its instructions, its model and its reasoning effort. Each change is a new version. A version becomes current only when the improver's evaluations keep it."
      />
      {failed && (
        <Problem>
          The versions can't be loaded right now. The page keeps trying.
        </Problem>
      )}
      {!versions && !failed && <Loading>Loading the versions</Loading>}
      {current && (
        <section className="panel" aria-labelledby="current-version">
          <h2 id="current-version">The current version</h2>
          <dl className="facts">
            <div>
              <dt>Version</dt>
              <dd className="mono">{current.number}</dd>
            </div>
            <div>
              <dt>Model</dt>
              <dd className="mono">{current.model}</dd>
            </div>
            <div>
              <dt>Reasoning effort</dt>
              <dd>{words(current.reasoning_effort)}</dd>
            </div>
            <div>
              <dt>Held-out accuracy</dt>
              <dd className="mono">
                <HeldOut version={current} measure="accuracy" />
              </dd>
            </div>
            <div>
              <dt>Held-out grade</dt>
              <dd className="mono">
                <HeldOut version={current} measure="grade" />
              </dd>
            </div>
          </dl>
        </section>
      )}
      {versions && (
        <section className="panel" aria-labelledby="versions">
          <h2 id="versions">Versions</h2>
          {versions.length === 1 && (
            <Empty>
              Only version 1 so far. Versions the improver proposes, and
              handlers approve, appear here.
            </Empty>
          )}
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Version</th>
                  <th scope="col">Status</th>
                  <th scope="col">Model</th>
                  <th scope="col">Reasoning effort</th>
                  <th scope="col" className="number">
                    Held-out accuracy
                  </th>
                  <th scope="col" className="number">
                    Held-out grade
                  </th>
                  <th scope="col">Approved by</th>
                  <th scope="col">Round</th>
                  <th scope="col">Created</th>
                </tr>
              </thead>
              <tbody>
                {versions.map((version) => (
                  <tr
                    key={version.number}
                    aria-current={version === shown ? "true" : undefined}
                  >
                    <td className="mono">
                      <a href={`#/configuration/${String(version.number)}`}>
                        Version {version.number}
                      </a>
                    </td>
                    <td>
                      <VersionChip version={version} />
                    </td>
                    <td className="mono">{version.model}</td>
                    <td>{words(version.reasoning_effort)}</td>
                    <td className="number">
                      <HeldOut version={version} measure="accuracy" />
                    </td>
                    <td className="number">
                      <HeldOut version={version} measure="grade" />
                    </td>
                    <td className="name">
                      {version.approved_by ?? "Set up with the records"}
                    </td>
                    <td className="mono name">
                      {version.round_id ? (
                        <RoundLink version={version} />
                      ) : (
                        <span className="muted">None</span>
                      )}
                    </td>
                    <td className="mono">{dateTime(version.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {shown && <VersionDetail key={shown.number} version={shown} />}
    </>
  );
}
