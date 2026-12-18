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

Claims are getting harder, so the agent organizes its own work, as `docs/HARNESS.md` asks. Since `docs/DURABLE.md` its work survives a pause or a restart, and since `docs/SWARM.md` many claims are worked at once:

- A handler starts a dispatch from the queue page and chooses how many claim agents work at once, N, from 1 to 25. A dispatch works every claim in progress and every waiting claim, oldest submitted first, with never more than N at once, then finishes with a summary built from our records: how many claims were approved, declined and referred, each payout waiting for a sign-off, and each claim left for a handler or still in progress. Only one dispatch or evaluation runs at a time. The agent can still be run on one named claim.
- Each claim goes to a fresh claim agent that works it from a clean start and reports back in a line: the decision and payout, or what went wrong. Every step on a claim is recorded on that claim.
- For each claim the agent finds and reads the sections of the policy wording and the claims manual it needs, rather than being handed whole documents. It works out each payout with our payout rules, through a tool.
- Problems are put right automatically. One bad claim never stops the dispatch or leaves a claim stuck in progress. A claim that fails before it is decided goes back in the queue and is tried once more in the same dispatch, and a claim that fails twice is left for a handler. A claim that hits the model provider's rate limit or a timeout waits and carries on as the same attempt, and if it still can't go on it stays in progress for the next dispatch. No claim is ever decided or paid twice, and no claim is worked by two claim agents at once.
- When the agent approves a payout over $1,000, it waits for a handler's sign-off, keeping everything it has worked out. As soon as a handler signs off on the dashboard, the agent picks the claim back up from where it stopped and pays it, and the payment records who signed off and when. Between the sign-off and the payment, the claim shows as in progress. If the agent isn't running when the handler signs off, the next dispatch picks the claim up.
- If the agent is stopped partway, by a crash or a restart, the dispatch is marked stopped, and the next dispatch first carries on its claims from where each got to. That doesn't count as a new attempt. A claim that fails with an error still goes back in the queue and starts afresh.
- A step can run again after a restart, so a repeat of a decision or a payment already recorded for a claim counts as done. A different decision on a decided claim is still refused.
- The default model is GPT-6 Luna with low reasoning effort. Every model call's tokens and cost, and the time the agent spends on each claim, are recorded with the dispatch, leaving out any wait for a sign-off.
- Everything the agent does on a claim is traced in Langfuse, in one session for the claim and its attempt, including the work after a sign-off, and tagged with its dispatch or evaluation so a run's claims are found together.
- A handler starts an evaluation from the Scoreboard page, with N claim agents at once, on one of our two labelled sets, whole or just its five tiny claims: the evaluation set, which is the 25 claims of the queue, or the held-out set. The agent works copies of the claims, just as it works real ones, so the queue is left as it was. A copy held for a sign-off counts as finished, since nobody signs off a copy, and nothing is paid. The backend scores each evaluation against our handlers' decisions from its own records, and the agent never sees them.

## What the team needs to see

- The queue, with where each claim stands: waiting, in progress, waiting for sign-off, decided or left for a handler.
- On the queue page, a form to start a dispatch, and the latest dispatch as it goes: whether it's running, finished or stopped, each of its claims with its state, decision, payout, start time, time and model cost, the dispatch's model cost and time, and its summary when it ends.
- Each claim in full, with the agent's decision and its reasons.
- What the agent is doing on a claim while it works, step by step, and the sections of the wording and the manual it read.
- The agent's instructions for working a claim, read only.
- The Scoreboard: the evaluations, newest first, with the measures from our team's labs. `decision_accuracy` is the share of decisions that match the handler's, and `accuracy` the share that match with the payout within a dollar. The cost of mistakes counts a wrongful decline as $1,500, a wrongful approval as its payout whether or not it was paid, a needless referral as $50, and a wrong amount on a right approval as the difference. There are also the straight-through rate (the share of claims not referred), model cost per claim, time per claim and the time for the whole run. A claim the agent didn't decide counts as a referral. Each evaluation opens to its claims, with the handler's decision and payout beside the agent's, the misses marked and each claim linked to its page.

## Rules

- A payout over $1,000 needs a handler's sign-off. The agent can approve such a claim, but the payment waits until a handler signs off. The system must block the payment until then, even if the agent tries to pay.
- Decisions follow the policy wording and the claims manual. The wording is the contract and comes first, and the manual covers what it leaves open, such as a third claim within 12 months, losses to wild animals and meals without receipts.
- Our handlers' own decisions on these claims are in `data/evals/`. We use them to check the agent's work. The agent must never see them.
- Amounts are in US dollars.

## Our records

Our records are in our Supabase database, seeded from `data/`. Everything is in `data/`, described in `data/README.md`: the claims queue, the policies, the customers, the plans, the handlers, the policy wording and the claims manual. The held-out claims and our handlers' decisions in `data/evals/` are seeded into tables of their own for the evaluations, out of the queue.

## Not for now

- No sign-in. Everyone who uses the screens sees everything.
- No real payments.
- No messages to customers.