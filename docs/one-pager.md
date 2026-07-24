# Campaign Kit — One-Page Summary

**What this is:** the Track B campaign production agent, running end-to-end on
a real Nebius Academy page — generation with brand and platform guardrails,
an LLM quality critic, a human approval loop, and platform-ready exports.
A quality×speed dial (5 profiles, 1–5) trades generation time for model
strength without ever touching the validator or critic. Details:
[README](../README.md) · flow: [ARCHITECTURE](ARCHITECTURE.md) · behavior:
[PLAYBOOK](../agent/PLAYBOOK.md).

## How I'd measure impact

- **Primary metric: campaign cycle time** — brief in → approved, launch-ready
  kit out. Baseline (assumption, stated): manual multi-channel kit production
  runs in days across copywriter, media buyer and review loops. This
  prototype: **minutes, not days — 1 to 3 minutes of generation including an
  automated LLM quality review, $0.10–0.26 of inference per kit**, one human
  review pass. (Reference run `20260723-221541`: 81s, $0.10.)
- **Quality gates:** first-pass approval rate (assets approved without edits),
  validator catch rate (violations stopped by code before a human or the LLM
  critic ever sees the copy), and critic revise rate (assets the critic sent
  back for one bounded fix before human review). Reference run: 0 hard
  errors, 3 soft warnings caught by the validator and auto-fixed pre-review.
- **Downstream, once live:** CTR / CVR of agent-produced variants vs. the
  human baseline — the RSA variants are built with genuinely distinct cores
  precisely so A/B tests can discriminate.
- Honesty note: the metric that ultimately matters is **conversion to
  pipeline and sale**; everything above is the leading chain, not the outcome.

## What breaks at 10× — and what I'd build next

- **Human review becomes the bottleneck** → tiered review: auto-approve
  low-risk asset types under stricter validation, humans on high-risk;
  reviewer assignment and queue SLAs.
- **Stateless runs** → persistent queue, idempotency keys, retry with
  backoff, per-provider rate-limit budgeting, cost caps per run.
- **Claims drift** → freshness policy on the knowledge base with page-change
  monitoring that re-triggers claim review; prompt registry + evals so copy
  quality regressions are caught like code regressions.
- **Activation** → Google Ads / LinkedIn APIs behind the same approval gate
  (today the export stops, by design, at import-ready CSVs).

## One tradeoff I made because of the time cap

I kept the seams deliberately thin. Lead capture is a **marked webhook stub**
— the exact point where the inbound engine would pick up, including the
lead's own assessment answers — and activation stops at **Ads Editor-ready
CSV export** instead of live platform APIs. The brand voice is **inferred
from the public site** (no internal guideline was available; assumption
marked in `config/brand.yml`). The production version adds platform push,
queues and idempotency, evals, and ingestion of the real brand guideline.

## Where the time went

Built AI-native: I directed agents working from specs I wrote — the prompts,
platform rules, brand guardrails, and approval flow are the deliverable; the
code enforces them. My focused hours went to scope, messaging strategy, claim
curation, copy review, and QA — the same operating model I would bring to
building this team's AI army.
