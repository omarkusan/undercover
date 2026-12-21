// A stand-in for the agent's service, for the end-to-end tests. It keeps each
// claim the backend asks it to pick up and lists them at /pick-ups, each
// dispatch, evaluation or round it's asked to start and lists them at /starts,
// and each decision on a round's proposal and each round stopped, which it lists
// at /round-calls, so the tests never reach the agent's service that
// `npm run dev` starts.
import { createServer } from "node:http";

const pickUps = [];
const starts = [];
const roundCalls = [];

function answer(response, status, body) {
  response.writeHead(status, { "content-type": "application/json" });
  response.end(JSON.stringify(body));
}

async function read(request) {
  let body = "";
  for await (const chunk of request) body += chunk;
  return body ? JSON.parse(body) : {};
}

createServer(async (request, response) => {
  const pickUp = /^\/claims\/([^/]+)\/pick-up$/.exec(request.url ?? "");
  const start = /^\/(dispatches|evaluations|rounds)$/.exec(request.url ?? "");
  const roundCall = /^\/rounds\/([^/]+)\/(decision|stop)$/.exec(
    request.url ?? "",
  );
  if (request.method === "POST" && pickUp) {
    pickUps.push(pickUp[1]);
    answer(response, 202, { claim_id: pickUp[1], status: "picking up" });
  } else if (request.method === "POST" && start) {
    const kind = { dispatches: "dispatch", evaluations: "evaluation" }[
      start[1]
    ];
    if (kind) {
      starts.push({ kind, ...(await read(request)) });
      answer(response, 202, { run_id: `${kind}-e2e${String(starts.length)}` });
    } else {
      starts.push({ kind: "round", ...(await read(request)) });
      answer(response, 202, { round_id: "round-e2e1", status: "starting" });
    }
  } else if (request.method === "POST" && roundCall) {
    const [, roundId, call] = roundCall;
    roundCalls.push({ round_id: roundId, call, ...(await read(request)) });
    answer(response, 202, { round_id: roundId });
  } else if (request.url === "/health") {
    answer(response, 200, { status: "ok" });
  } else if (request.url === "/pick-ups") {
    answer(response, 200, pickUps);
  } else if (request.url === "/starts") {
    answer(response, 200, starts);
  } else if (request.url === "/round-calls") {
    answer(response, 200, roundCalls);
  } else {
    answer(response, 404, { detail: "Not Found" });
  }
}).listen(8003, "127.0.0.1");
