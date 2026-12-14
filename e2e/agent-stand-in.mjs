// A stand-in for the agent's service, for the end-to-end tests. It keeps each
// claim the backend asks it to pick up and lists them at /pick-ups, so a
// sign-off never reaches the agent's service that `npm run dev` starts.
import { createServer } from "node:http";

const pickUps = [];

function answer(response, status, body) {
  response.writeHead(status, { "content-type": "application/json" });
  response.end(JSON.stringify(body));
}

createServer((request, response) => {
  const pickUp = /^\/claims\/([^/]+)\/pick-up$/.exec(request.url ?? "");
  if (request.method === "POST" && pickUp) {
    pickUps.push(pickUp[1]);
    answer(response, 202, { claim_id: pickUp[1], status: "picking up" });
  } else if (request.url === "/health") {
    answer(response, 200, { status: "ok" });
  } else if (request.url === "/pick-ups") {
    answer(response, 200, pickUps);
  } else {
    answer(response, 404, { detail: "Not Found" });
  }
}).listen(8003, "127.0.0.1");
