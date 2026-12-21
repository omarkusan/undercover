// A stand-in for Supabase Auth, for the end-to-end tests. It signs in the three
// handlers in data/handlers.json with the password below, signs their tokens with
// a key of its own, serves the matching public key as Supabase does, and answers
// the browser's cross-origin checks, so the tests never reach Supabase.
import { generateKeyPairSync, randomUUID, sign } from "node:crypto";
import { readFileSync } from "node:fs";
import { createServer } from "node:http";

const PASSWORD = "e2e-password";
const KID = "e2e-key";
const LIFETIME = 3600;

const handlers = JSON.parse(
  readFileSync(new URL("../data/handlers.json", import.meta.url), "utf8"),
);
const { privateKey, publicKey } = generateKeyPairSync("ec", {
  namedCurve: "P-256",
});
const jwks = {
  keys: [
    {
      ...publicKey.export({ format: "jwk" }),
      kid: KID,
      alg: "ES256",
      use: "sig",
    },
  ],
};

function base64url(value) {
  return Buffer.from(value).toString("base64url");
}

function token(email) {
  const now = Math.floor(Date.now() / 1000);
  const header = base64url(
    JSON.stringify({ alg: "ES256", typ: "JWT", kid: KID }),
  );
  const claims = base64url(
    JSON.stringify({
      sub: email,
      email,
      aud: "authenticated",
      role: "authenticated",
      iat: now,
      exp: now + LIFETIME,
    }),
  );
  const signature = sign("sha256", Buffer.from(`${header}.${claims}`), {
    key: privateKey,
    dsaEncoding: "ieee-p1363",
  });
  return `${header}.${claims}.${base64url(signature)}`;
}

function answer(request, response, status, body) {
  response.writeHead(status, {
    "content-type": "application/json",
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET, POST, OPTIONS",
    "access-control-allow-headers":
      request.headers["access-control-request-headers"] ?? "*",
  });
  response.end(body === undefined ? "" : JSON.stringify(body));
}

async function read(request) {
  let body = "";
  for await (const chunk of request) body += chunk;
  return JSON.parse(body);
}

createServer(async (request, response) => {
  const url = new URL(request.url ?? "/", "http://localhost");
  if (request.method === "OPTIONS") {
    answer(request, response, 204);
  } else if (url.pathname === "/auth/v1/token" && request.method === "POST") {
    const { email, password } = await read(request);
    if (password !== PASSWORD || !handlers.some((h) => h.email === email)) {
      answer(request, response, 400, {
        error_code: "invalid_credentials",
        msg: "Invalid login credentials",
      });
      return;
    }
    answer(request, response, 200, {
      access_token: token(email),
      token_type: "bearer",
      expires_in: LIFETIME,
      expires_at: Math.floor(Date.now() / 1000) + LIFETIME,
      refresh_token: randomUUID(),
      user: { id: email, aud: "authenticated", role: "authenticated", email },
    });
  } else if (url.pathname === "/auth/v1/logout") {
    answer(request, response, 204);
  } else if (url.pathname === "/auth/v1/.well-known/jwks.json") {
    answer(request, response, 200, jwks);
  } else if (url.pathname === "/health") {
    answer(request, response, 200, { status: "ok" });
  } else {
    answer(request, response, 404, { msg: "Not Found" });
  }
}).listen(8004, "127.0.0.1");
