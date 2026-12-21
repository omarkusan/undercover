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
- When the agent approves a payout over the approval limit, $1,000 to start with, it waits for a handler's sign-off, keeping everything it has worked out. As soon as a handler who can sign off over the limit does so on the dashboard, the agent picks the claim back up from where it stopped and pays it, and the payment records who signed off and when. Between the sign-off and the payment, the claim shows as in progress. If the agent isn't running when the handler signs off, the next dispatch picks the claim up.
- If the agent is stopped partway, by a crash or a restart, the dispatch is marked stopped, and the next dispatch first carries on its claims from where each got to. That doesn't count as a new attempt. A claim that fails with an error still goes back in the queue and starts afresh.
- A step can run again after a restart, so a repeat of a decision or a payment already recorded for a claim counts as done. A different decision on a decided claim is still refused.
- The agent works from the current version of its configuration, below. Version 1 is GPT-6 Luna with low reasoning effort. Every model call's tokens and cost, and the time the agent spends on each claim, are recorded with the dispatch, leaving out any wait for a sign-off.
- Everything the agent does on a claim is traced in Langfuse, in one session for the claim and its attempt, including the work after a sign-off, and tagged with its dispatch or evaluation so a run's claims are found together.
- A handler starts an evaluation from the Scoreboard page, with N claim agents at once, on one of our two labelled sets, whole or just its five tiny claims: the evaluation set, which is the 25 claims of the queue, or the held-out set. The agent works copies of the claims, just as it works real ones, so the queue is left as it was. A copy held for a sign-off counts as finished, since nobody signs off a copy, and nothing is paid. The backend scores each evaluation against our handlers' decisions from its own records, and the agent never sees them.

## Improving the agent

Since `docs/IMPROVE.md`, an improver proposes changes to the claim agent, and our senior handlers decide which to try:

- The claim agent's instructions, model and reasoning effort make up its configuration, kept in versions. Each version records what changed, the reason, who proposed and approved it and when, and the round it came from. Dispatches and evaluations record the version they used. A dispatch always uses the current version, and so does an evaluation started on the Scoreboard.
- A judge grades each claim's explanation in an evaluation against the handler's reason and reference: a grade from F to A, scored from 0 to 3, and whether the agent gave the same grounds and the same section. Its cost is recorded with the evaluation, apart from the agent's.
- A senior handler starts a round of improvement on the Improvement page, and can stop it. Only one round is open at a time, and a round works to the settings as they stood when it started. The round first gives the current version its scores if it has none: one evaluation of the evaluation set and two of the held-out set. Then the improver reads how the agent did on the evaluation set, with our handlers' decisions and reasons, and proposes one change. A senior handler approves or rejects it, with a reason the improver reads. An approved change becomes a new version, which is evaluated the same three times. It becomes the current version only if our rule keeps it: its held-out scores meet the business objectives, at least one measure improves by more than its noise, and none gets worse by more than its tolerance. Otherwise it's rolled back. Last, the improver proposes a better version of its own recipe, which a senior handler also approves or rejects.
- The improver can't change the business objectives, the noise and tolerance, the spending limit, the models allowed, the approval limit, the evaluation sets or the judge, and nothing it proposes takes effect until a handler approves it.
- Each round has a spending limit, covering the improver's model calls, all of its evaluations and the judge. The improver is refused an evaluation likely to cost more than is left, and once a round has spent its limit no new claim starts in its evaluations. A version whose evaluations were stopped, or that the round can't afford to evaluate, is rolled back.
- The improver's work in a round is traced in Langfuse in one session named after the round, and its evaluations' claims are tagged with the round.

## Signing in and the settings

- Our handlers sign in to the dashboard with their email address and password. There's no sign-up, and every page needs a signed-in handler. The backend checks the handler on every action: signing off a payout, starting a dispatch, an evaluation or a round, stopping a round, approving or rejecting a proposal and changing a setting.
- Dana Whitfield is our senior handler. Only a handler who can sign off payouts over the limit may sign them off, start or stop a round, approve or reject the improver's proposals or change a setting. Anyone else is told what they can't do and why, and the backend refuses it too.
- The settings are the approval limit, the business objectives, the noise and tolerance for each measure, the spending limit for each round and the claim agents at once in a round's evaluations. Every handler can see them, with who changed each last and when, and the models allowed. A new approval limit applies to the next decision.

## What the team needs to see

- The queue, with where each claim stands: waiting, in progress, waiting for sign-off, decided or left for a handler.
- On the queue page, a form to start a dispatch, and the latest dispatch as it goes: whether it's running, finished or stopped, each of its claims with its state, decision, payout, start time, time and model cost, the dispatch's model cost and time, and its summary when it ends.
- Each claim in full, with the agent's decision and its reasons.
- What the agent is doing on a claim while it works, step by step, and the sections of the wording and the manual it read.
- Who is signed in, on every page, with a way to sign out.
- The Configuration page: the current version with its held-out scores, every version with its scores, and what any version changed from the one before, read only.
- The Improvement page: the open round's stage as it goes and what it has spent, the proposal waiting with its reason and a diff, the rounds so far with the held-out scores before and after, the verdict and why, who approved or rejected what and the cost, a chart of each version's held-out accuracy and grade, and the improver's recipe in its versions.
- The Settings page, with the appearance, light, dark or the same as the computer.
- The Scoreboard: the evaluations, newest first, with the measures from our team's labs. `decision_accuracy` is the share of decisions that match the handler's, and `accuracy` the share that match with the payout within a dollar. The cost of mistakes counts a wrongful decline as $1,500, a wrongful approval as its payout whether or not it was paid, a needless referral as $50, and a wrong amount on a right approval as the difference. There are also the judge's average grade and its cost, the straight-through rate (the share of claims not referred), model cost per claim, time per claim and the time for the whole run. A claim the agent didn't decide counts as a referral. Each evaluation opens to its claims, with the handler's decision and payout beside the agent's, the misses marked and each claim linked to its page.

## Rules

- A payout over the approval limit, a setting that starts at $1,000, needs the sign-off of a handler who can sign off over the limit. The agent can approve such a claim, but the payment waits until such a handler signs off. The system must block the payment until then, even if the agent tries to pay.
- Decisions follow the policy wording and the claims manual. The wording is the contract and comes first, and the manual covers what it leaves open, such as a third claim within 12 months, losses to wild animals and meals without receipts.
- Our handlers' own decisions on these claims are in `data/evals/`. We use them to check the agent's work. The claim agent must never see them. The improver reads our handlers' decisions and reasons on the evaluation set, and only the scores of the held-out set. The dashboard shows both sets' decisions.
- Amounts are in US dollars.

## Our records

Our records are in our Supabase database, seeded from `data/`. Everything is in `data/`, described in `data/README.md`: the claims queue, the policies, the customers, the plans, the handlers with their email addresses, the policy wording, the claims manual, the improvement settings and the models allowed. Seeding also makes version 1 of the configuration and of the improver's recipe. The held-out claims and our handlers' decisions in `data/evals/` are seeded into tables of their own for the evaluations, out of the queue.

## Not for now

- No real payments.
- No messages to customers.