# TerraScan Delivery Plan

Status: Draft v0.2 (2026-12-13), for proposal v2 (wildfire damage and recovery).
Related: [spec.md](spec.md), [tasks.md](tasks.md)

## Principles

1. **Kill the biggest risk first.** The risks are in the data: label quality, Sentinel-1 availability, smoke and per-tile speed. M1 to M4 prove the science before serious backend or UI work.
2. **Kingston is the north star.** Every milestone is checked against the 2025 Kingston fire. If something doesn't work there, it doesn't work.
3. **Thin vertical slices.** Get one tile working end to end before many tiles, users or cloud.
4. **Local first, cloud last.** Everything runs in Docker Compose until M8.
5. **Freeze contracts early.** The grid, class scheme, label rules and splits are frozen in M0–M2.
6. **Security is built in each milestone.** M9 only verifies it (spec §15).
7. **Stretch stays stretch.** Nothing in spec §2 "Stretch" starts until M9 passes.

## Timeline

This assumes ~16 weeks from 2026-12-14 (spec Q1). Re-plan at each milestone review.

| Milestone | Weeks | Goal | Exit criteria |
|-----------|-------|------|---------------|
| M0 Foundations | 1 | Repo, tooling, frozen contracts | CI green. Grid, CRS, classes, label-rule and security ADRs merged. |
| M1 Data spike | 1–3 | Prove the signal on Kingston | Kingston dNBR severity, S1 log ratio and smoke mask all look right. S1 RTC latency measured. Per-tile time measured. |
| M2 Dataset | 3–5 | Canada-wide training data, NL held out | Fire catalogue, chips (initial and extended), frozen splits, class counts report |
| M3 Baselines | 5 | Numbers to beat | dNBR, RF and radar-threshold metrics on NL test fires in MLflow |
| M4 Models | 6–8 | Optical and radar U-Nets | Optical U-Net beats both baselines. Radar U-Net beats the threshold. ONNX parity. Model cards. |
| M5 Pipeline (local) | 7–10 | Jobs, queue, workers, caches, merge, best-available | A 100 km² Kingston job runs end to end in Compose. Killing a worker loses no tasks. |
| M6 Exposure + recovery | 10–11 | Assets and recovery series | Kingston likely-affected building count produced. Recovery series for 2 NL fires. |
| M7 Frontend | 11–13 | Usable damage view | Fire pick → job → progress → layers → assets → recovery, in a Playwright test |
| M8 Cloud | 13–14 | Azure, set up by hand (ADR 0035), and CI/CD | Auto deploy on `main`. Database behind a firewall (ADR 0039). Budget alert. Scale to zero. |
| M9 Evaluation + hardening | 14–15 | Prove it | Kingston case study, time-to-first-estimate table, NFR load tests, security review, practitioner feedback |
| M10 Deliverables | 16 | Ship | Evaluation report, demo video, README, ADRs |

M4 and M5 overlap on purpose. Until M4 is done, the pipeline uses the dNBR baseline wrapped as an ONNX "model".

## Dependency graph

```
M0 ─► M1 ─► M2 ─► M3 ─► M4 ──────────────┐
       │                                 ▼
       └────────► M5 ─► M6 ─► M7 ─► M8 ─► M9 ─► M10
                  (dNBR stand-in until M4)
Practitioner contact: request in M5, feedback by M8, written up in M9
```

## Decision gates

| Gate | When | Question | If "no" |
|------|------|----------|---------|
| G1 | End of M1 | Per-tile time (S1 + S2, pre + post) < 2 min, and S1 RTC usable for NL? | Lower the area cap, cache pre composites more aggressively, or switch to GRD (spec Q3) |
| G2 | End of M2 | ≥ 150 usable training fires, and ≥ 5 NL test fires with labels? | Relax the selection filters, or add 2025 fires once NBAC publishes them |
| G3 | End of M4 | Does the optical U-Net beat both baselines? | Ship the best baseline behind the same ONNX interface, and report honestly |
| G4 | End of M4 | Does the radar U-Net beat the threshold? | Ship the radar threshold as the early estimate |
| G5 | End of M8 | Is monthly cost within budget? | Lower the replica max, shorten DB uptime, drop the explain worker |

## Risks

| Risk | Likelihood | Impact | Mitigation | Early signal |
|------|-----------|--------|------------|--------------|
| Circular labels (dNBR labels vs dNBR baseline) | High if ignored | High | Extended-assessment labels, initial-assessment inputs (spec §6.3) | Baseline 1 scores near 1.0 |
| Smoke not flagged by SCL | High | Medium | Smoke-suspect mask, radar fallback | Kingston post-fire scenes in M1 |
| S1 RTC gaps or latency in NL | Medium | High | Measure in M1, GRD fallback | M1 coverage report |
| Few labelled NL test fires | Medium | High | Include all NL fires 2017–2025. Kingston via CNFDB if NBAC 2025 is missing. | M2 counts |
| OSM buildings incomplete | High | Medium | Add Microsoft footprints. Report per-source counts. | Kingston count gap |
| Per-tile time too slow | Medium | Medium | Composite cache, concurrency, area cap | M1 timing |
| Misuse or misreading of affected-building maps | Low | High | Owner-only results, no addresses, "likely affected" wording, disclaimer | Wording test, review |
| Azure cost creep | Medium | Medium | Hard limits, budget alert, weekly check | M8 cost report |
| Secret leaked to the public repo | Medium | High | gitleaks, push protection, managed identity and OIDC | gitleaks alert. If it happens: rotate first, then clean history. |
| Scope too large | High | High | This plan. Stretch locked. Cut order below. | Weekly review |

## Cut order if late

Cut these in order, top first:

1. Grad-CAM
2. Radar U-Net (keep the radar threshold baseline as the early estimate)
3. Recovery UI polish (keep the API and the chart)
4. SSE (keep polling)
5. Azure deployment (demo from Compose and record the video)

**Never cut:**

- The extended-assessment label rule and the NL held-out test split.
- Both baselines.
- The Kingston case study and the time-to-first-estimate table.
- Tile lease, retry and dead-letter logic.
- The model regression gate.
- Auth, IDOR tests and the "likely affected" wording.
- Secret scanning, and the private network for any cloud deployment.

## Weekly routine

- Monday: pick tasks from [tasks.md](tasks.md).
- Friday: tick off tasks, update the milestone status, re-check the risks, push.
- Each milestone ends with a review note in `docs/reviews/Mx.md`: what was done, what slipped, decisions made.
