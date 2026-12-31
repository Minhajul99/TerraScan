# ADR 0046: The CI checks the registered models

- Status: Proposed
- Date: 2026-12-30
- Spec: §9.1, §15.6
- Builds on: [ADR 0021](0021-model-training.md), [ADR 0042](0042-deploy-from-github.md)

## Context

The spec asks for a model gate in the CI on 50 fixed tiles. Until now it ran only on the developer's computer, because the tiles and the models were only there. Since T-2.6 both are in a private container in Azure. The repository is public, and so are the logs of its workflows.

## Decision

- The job `model` runs on each push to `main`. Nothing is built or deployed if it fails.
- It downloads the 50 tiles and the two registered ONNX files, about 290 MB, and checks each file against its hash in git.
- It scores both models. A score must be the one in `config/models.toml`, within 0.0005. It may be at most 0.01 below the model that was registered before.
- "Before" is the newest older version of `config/models.toml` with another model file. So the check does not depend on how many commits are in one push.
- It logs in as `id-terrascan-ci`, with a token that lasts for minutes. This identity can only read the container `training`. Azure accepts it only from this repository and its environment `models`, which only accepts `main`.

## Alternatives considered

- **The identity that deploys:** one identity less. Rejected: it can change our apps, and this job installs packages.
- **`dvc pull` in the CI:** it needs DVC and its packages, and is made for whole folders.
- **Only when a model changes:** saves about a minute. Rejected for now: code of the pipeline can also change the score, and a list of such files is easy to get wrong.
- **The tiles in git:** 110 MB of data. The spec keeps large data out of git.

## Consequences

- A pull request is not checked. It cannot log in to Azure, and that is intended.
- If Azure cannot be reached, the CI fails and nothing is deployed.
- The check says nothing about the 50 tiles themselves. A new regression set needs both models scored again.
- A better score than the registered one also fails. Then `config/models.toml` has to be written again with `gate register`.
