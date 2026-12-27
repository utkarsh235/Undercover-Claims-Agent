# Design

The agent is allowed to be wrong about a claim. It isn't allowed to pay twice, overpay without a person, or lose a claim. Every choice below follows from that.

## 1. Rules live in the backend, not the prompt

The $1,000 sign-off, one payment per claim, the cap on a run and the two-try limit are enforced in the API and the database. A prompt is a request, and a model can ignore it.

- **Alternative:** tell the agent the rules and trust it. This is simpler, but one bad reply could pay a claim.
- **Cost:** some rules appear in two places, in the instructions and in code.

## 2. Status changes are guarded updates

A claim moves with `UPDATE ... WHERE status = 'in_progress'`, and the row count says who won. The payments table has the claim id as its primary key.

- **Alternative:** read the status, check it, then write. Two requests could both pass the check.
- **Cost:** callers must handle a 409.

## 3. A fresh agent for each claim

The queue agent hands each claim to a new claim agent and gets one line back.

- **Alternative:** one agent for the whole queue. Its context would grow with every claim, making each step cost more, and facts from one claim could leak into another.
- **Cost:** each claim agent looks up the same rules again.

## 4. Look the rules up, don't paste them in

The claim agent lists, searches and reads numbered sections. The dashboard shows which ones it read, so a handler can check its basis for a decision.

- **Alternative:** put both documents in the prompt. It works while they're short, but costs more per call and leaves no record of what mattered.
- **Alternative:** embeddings and a vector database. The documents are short, numbered and share the claims' vocabulary, so keyword search is enough. I'd change this if searches started missing sections that use different words.
- **Cost:** more model calls, often 10 to 15 sections per claim.

## 5. Failure is a normal result

`attempt()` catches any error, releases the claim and reports one line. "Left for a handler" is separate from "referred": a referral is a judgement on the claim, while a claim that failed twice hasn't been judged at all.

- **Alternative:** let errors stop the run. One bad claim would block the rest.

## 6. SQLite

One file, no server, easy to reset. Write-ahead logging lets the dashboard read while the agent writes.

- **Alternative:** PostgreSQL. I'd move when claims are worked in parallel or the backend runs on more than one machine.

## 7. Score the payout as well as the decision

A claim counts as fully right only when the decision matches the handler's and the payout is within $1. Approving everything gets 56% of decisions right but only 20% fully right.

- **Alternative:** ask another model to judge. These answers are exact, so a direct comparison is cheaper and can't be argued with. A judge would help for grading the written reasons.
- **Cost:** the reasons aren't scored, so a right answer for a wrong reason passes.

## What I'd do next

1. Score the 25 held-out claims, to check that prompt changes generalise.
2. Record tokens, cost and time for each claim.
3. Work claims in parallel.
4. Let a handler overturn a decision and record why.
