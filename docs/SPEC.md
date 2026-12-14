# The claims pilot

From the head of claims operations at UnderCover Travel Insurance.

## How claims work today

UnderCover sells travel insurance on three plans: Economy, Premium and First. Our three claims handlers work through a queue of claims by hand. For each claim, a handler reads the customer's story and documents and checks them against the policy and our policy wording. Then they approve the claim with a payout, decline it or refer it. A claim is referred when it needs someone's judgment or more information, as the claims manual explains.

## The pilot

We want an AI agent, the UnderCover Agent, to work the queue the way a handler does. For each claim it should:

- read the claim, the customer's policy and claim history, and the parts of the policy wording and the claims manual it needs
- approve, decline or refer the claim
- work out the payout when it approves
- explain the decision in two or three sentences, along with the relevant section of the policy

Our goal is to handle claims straight through, as accurately as our handlers do.

## Working the queue

Claims are getting harder, so the agent organizes its own work, as `docs/HARNESS.md` asks. Since `docs/DURABLE.md`, its work also survives a pause or a restart:

- One run works the whole queue. We start the agent once, and it works every waiting claim in the order it chooses, then finishes with a short summary for the handlers. A run can be capped at a number of claims, leaving the rest waiting, and the agent can still be run on one named claim.
- The agent plans each run as a to-do list and keeps it up to date, with each item to do, in progress, done or left for a handler.
- Each claim goes to a fresh helper that works it from a clean start and reports back in a line: the decision and payout, or what went wrong. Every step on a claim is recorded on that claim.
- For each claim the agent finds and reads the sections of the policy wording and the claims manual it needs, rather than being handed whole documents. It works out each payout with our payout rules, through a tool.
- Problems are put right automatically. One bad claim never stops the run or leaves a claim stuck in progress. A claim that fails before it is decided goes back in the queue to be tried again, and a claim that fails twice is left for a handler. No claim is ever decided or paid twice. Before it finishes, the agent checks that it hasn't missed a waiting claim within its cap.
- When the agent approves a payout over $1,000, it waits for a handler's sign-off, keeping everything it has worked out. As soon as a handler signs off on the dashboard, the agent picks the claim back up from where it stopped and pays it, and the payment records who signed off and when. Between the sign-off and the payment, the claim shows as in progress. If the agent isn't running when the handler signs off, it picks the claim up the next time it runs.
- If the agent is stopped partway through a claim, by a crash, a restart or Ctrl-C, the next run first carries on with that claim from where it got to. That doesn't count as a new attempt, and the stopped run is closed. A claim that fails with an error still goes back in the queue and starts afresh.
- A step can run again after a restart, so a repeat of a decision or a payment already recorded for a claim counts as done. A different decision on a decided claim is still refused.
- Everything the agent does on a claim is traced in Langfuse, in one session for the claim and its attempt, including the work after a sign-off.

## What the team needs to see

- The queue, with where each claim stands: waiting, in progress, waiting for sign-off, decided or left for a handler.
- The agent's to-do list for the current run, on the queue page, as it fills in and is ticked off.
- Each claim in full, with the agent's decision and its reasons.
- What the agent is doing on a claim while it works, step by step, and the sections of the wording and the manual it read.
- The agent's instructions for running the queue and for working a claim, read only.

## Rules

- A payout over $1,000 needs a handler's sign-off. The agent can approve such a claim, but the payment waits until a handler signs off. The system must block the payment until then, even if the agent tries to pay.
- Decisions follow the policy wording and the claims manual. The wording is the contract and comes first, and the manual covers what it leaves open, such as a third claim within 12 months, losses to wild animals and meals without receipts.
- Our handlers' own decisions on these claims are in `data/evals/`. We use them to check the agent's work. The agent must never see them.
- Amounts are in US dollars.

## Our records

Our records are in our Supabase database, seeded from `data/`. Everything is in `data/`, described in `data/README.md`: the claims queue, the policies, the customers, the plans, the handlers, the policy wording and the claims manual. The held-out claims in `data/evals/` are for checking the agent later and stay out of the queue.

## Not for now

- No sign-in. Everyone who uses the screens sees everything.
- No real payments.
- No messages to customers.