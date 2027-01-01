# ADR 0042: GitHub deploys main to Azure, without a password

- Status: Accepted. The CI checks the models since [ADR 0046](0046-model-check-in-the-ci.md).
- Date: 2026-12-28
- Spec: §15.6, §15.8
- Builds on: [ADR 0035](0035-manual-azure-setup-and-identities.md), [ADR 0040](0040-images-on-ghcr.md)

## Context

Azure is set up by hand, but a new version should reach it without work by hand. The repository and the logs of its workflows are public. Azure Static Web Apps has no upload with an identity: Microsoft's tool wants a token that can replace the website and that does not end.

The spec asks for a model gate in the CI. It needs the training images, which are not in the cloud yet (T-2.6).

## Decision

**When**

- `deploy.yml` starts when the CI has passed on `main`. Nothing from a pull request or a fork is deployed.
- It can also be started by hand for any commit of `main`, for example to go back.
- Deployments run one after the other, and are never cancelled halfway.
- All changes are pushed to `main` directly, because one person works on this project.

**Who**

- GitHub logs in as the identity `id-terrascan-deploy` with a token that lasts for minutes. Azure accepts it only from this repository and its environment `production`, which only accepts `main`.
- Its role has six actions: read and change container apps, join their environment, give them an identity, read the static web app, and list its upload token. It has no access to the database, the files or the logs.
- The upload token is asked for at each deployment and hidden in the log. It is not stored in GitHub.
- The job that logs in installs no packages. The website is built in another job, which cannot log in.
- `main` cannot be deleted, and its history cannot be rewritten.

**What** (`terrascan/deploy.py`)

- All three apps get the image of the commit, by its digest. Nothing else in their settings changes.
- Then the API is checked as a visitor sees it: it is ready, asks for a sign-in, and hides its docs. If an app does not start or a check fails, the old images are put back and the workflow fails.
- The website comes last. It must show the new page with its security headers.
- If the commit changes the database, nothing is deployed. The developer changes the database by hand, and then starts the workflow by hand.
- Models are never deployed. They are registered by hand after the local model gate (ADR 0021).

## Alternatives considered

- **A client secret of Azure in GitHub:** can leak, and works from everywhere. The spec forbids it.
- **The action `azure/login` and the Azure CLI:** common. Rejected because the login is two requests, and each action in this job is more code that could change our apps.
- **Microsoft's action for static web apps:** it runs the newest version of an image on each start. We run the same image, pinned by digest.
- **A click for each deployment:** safer against a mistake. Not needed as long as one person pushes to `main`.
- **Change the database from the workflow:** the workflow would need an admin login to the database.

## Consequences

- Whoever can push to `main` can run code with the rights of our apps. The account on GitHub needs two-factor login.
- The website and the API change a few minutes apart. A change of the API must still work with the website before it.
- Each deployment starts the worker for about 5 minutes.
- If the upload of the website fails, the apps keep the new version.
- The digest of the upload tool is updated by hand.
- The CI also checks the registered models before a deployment ([ADR 0046](0046-model-check-in-the-ci.md)).
