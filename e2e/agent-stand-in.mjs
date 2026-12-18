// A stand-in for the agent's service, for the end-to-end tests. It keeps each
// claim the backend asks it to pick up and lists them at /pick-ups, and each
// dispatch or evaluation it's asked to start and lists them at /starts, so the
// tests never reach the agent's service that `npm run dev` starts.
import { createServer } from "node:http";

const pickUps = [];
const starts = [];

function answer(response, status, body) {
  response.writeHead(status, { "content-type": "application/json" });
  response.end(JSON.stringify(body));
}

async function read(request) {
  let body = "";
  for await (const chunk of request) body += chunk;
  return JSON.parse(body);
}

createServer(async (request, response) => {
  const pickUp = /^\/claims\/([^/]+)\/pick-up$/.exec(request.url ?? "");
  const start = /^\/(dispatches|evaluations)$/.exec(request.url ?? "");
  if (request.method === "POST" && pickUp) {
    pickUps.push(pickUp[1]);
    answer(response, 202, { claim_id: pickUp[1], status: "picking up" });
  } else if (request.method === "POST" && start) {
    const kind = start[1] === "dispatches" ? "dispatch" : "evaluation";
    starts.push({ kind, ...(await read(request)) });
    answer(response, 202, { run_id: `${kind}-e2e${String(starts.length)}` });
  } else if (request.url === "/health") {
    answer(response, 200, { status: "ok" });
  } else if (request.url === "/pick-ups") {
    answer(response, 200, pickUps);
  } else if (request.url === "/starts") {
    answer(response, 200, starts);
  } else {
    answer(response, 404, { detail: "Not Found" });
  }
}).listen(8003, "127.0.0.1");
