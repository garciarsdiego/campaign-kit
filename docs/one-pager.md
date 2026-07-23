# Campaign Kit — One-Page Summary

**What this is:** the Track B campaign production agent, running end-to-end on
a real Nebius Academy page — generation with brand and platform guardrails, a
human approval loop, and platform-ready exports. Details: [README](../README.md)
· flow: [ARCHITECTURE](ARCHITECTURE.md) · behavior: [PLAYBOOK](../agent/PLAYBOOK.md).

## How I'd measure impact

- **Primary metric: campaign cycle time** — brief in → approved, launch-ready
  kit out. Baseline (assumption, stated): manual multi-channel kit production
  runs in days across copywriter, media buyer and review loops. This
  prototype's reference run: **~87 seconds of generation, ~$0.09 of
  inference**, one human review pass.
- **Quality gates:** first-pass approval rate (assets approved without edits)
  and validator catch rate (violations stopped by code before a human ever
  reads the copy). Reference run: 0 hard errors, 3 soft warnings surfaced to
  review.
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
