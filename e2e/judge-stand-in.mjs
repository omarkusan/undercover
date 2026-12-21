// A stand-in for OpenRouter's Decisions endpoint, which the backend's judge
// calls, for the end-to-end tests. It grades an explanation B when the agent's
// decision is the handler's and F when it isn't, as Jev answers: a score weighted
// by each grade's probability, and the two checks. It counts the calls at /calls.
import { createServer } from "node:http";

let calls = 0;

const AGREES = {
  probabilities: { 0: 0, 1: 0.1, 2: 0.8, 3: 0.1 },
  sameGrounds: 0.9,
  sameSection: 0.8,
};
const DISAGREES = {
  probabilities: { 0: 0.7, 1: 0.2, 2: 0.1, 3: 0 },
  sameGrounds: 0.2,
  sameSection: 0.3,
};

function answer(response, status, body) {
  response.writeHead(status, { "content-type": "application/json" });
  response.end(JSON.stringify(body));
}

async function read(request) {
  let body = "";
  for await (const chunk of request) body += chunk;
  return JSON.parse(body);
}

function grade(state) {
  const { probabilities, sameGrounds, sameSection } =
    state.agent.decision === state.handler.decision ? AGREES : DISAGREES;
  const score = Object.entries(probabilities).reduce(
    (sum, [level, share]) => sum + Number(level) * share,
    0,
  );
  return {
    model: "typesafe/jev-1.13",
    answers: {
      grade: { type: "score", score, probabilities },
      same_grounds: { type: "noul", noul: sameGrounds },
      same_section: { type: "noul", noul: sameSection },
    },
    usage: { input_tokens: 900, output_tokens: 3, cost: 0.00002 },
  };
}

createServer(async (request, response) => {
  if (request.method === "POST" && request.url === "/api/alpha/decisions") {
    if (!request.headers.authorization?.startsWith("Bearer ")) {
      answer(response, 401, { error: { message: "No key" } });
      return;
    }
    calls += 1;
    const { state } = await read(request);
    answer(response, 200, grade(state));
  } else if (request.url === "/health") {
    answer(response, 200, { status: "ok" });
  } else if (request.url === "/calls") {
    answer(response, 200, { calls });
  } else {
    answer(response, 404, { detail: "Not Found" });
  }
}).listen(8005, "127.0.0.1");
