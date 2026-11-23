import { api, type ClaimStatus, type Run, type TodoStatus } from "./api";
import { dateTime } from "./format";
import { useData } from "./useData";

const todoLabels: Record<TodoStatus, string> = {
  to_do: "To do",
  in_progress: "In progress",
  done: "Done",
  left_for_handler: "Left for a handler",
};

const runLabels: Record<Run["status"], string> = {
  running: "Running",
  finished: "Finished",
  stopped: "Stopped",
};

// To-do items and runs share the claim states' colors.
const todoColors: Record<TodoStatus, ClaimStatus> = {
  to_do: "waiting",
  in_progress: "in_progress",
  done: "decided",
  left_for_handler: "left_for_handler",
};

const runColors: Record<Run["status"], ClaimStatus> = {
  running: "in_progress",
  finished: "decided",
  stopped: "left_for_handler",
};

function RunDetails({ run }: Readonly<{ run: Run }>) {
  const done = run.todos.filter((todo) => todo.status === "done").length;
  return (
    <>
      <p className="run-meta muted">
        <span className={`status status-${runColors[run.status]}`}>
          {runLabels[run.status]}
        </span>
        <span>
          Started{" "}
          <time className="mono" dateTime={run.started_at}>
            {dateTime(run.started_at)}
          </time>
        </span>
        <span>
          Up to {run.max_claims} {run.max_claims === 1 ? "claim" : "claims"}
        </span>
        <span>
          {done} of {run.todos.length} done
        </span>
      </p>
      {run.todos.length === 0 ? (
        <p className="muted">The agent hasn't written its list yet.</p>
      ) : (
        <ol className="todos">
          {run.todos.map((todo) => (
            <li key={todo.text}>
              <span className={`status status-${todoColors[todo.status]}`}>
                {todoLabels[todo.status]}
              </span>
              <span>{todo.text}</span>
            </li>
          ))}
        </ol>
      )}
      {run.summary && (
        <p className={run.status === "stopped" ? "alert" : "prose summary"}>
          {run.summary}
        </p>
      )}
    </>
  );
}

export function TodoPanel() {
  const { data: run } = useData(api.latestRun, true);

  return (
    <section className="panel" aria-labelledby="todos">
      <h2 id="todos">The agent's to-do list</h2>
      {run === null && <p className="muted">No run yet.</p>}
      {run && <RunDetails run={run} />}
    </section>
  );
}
