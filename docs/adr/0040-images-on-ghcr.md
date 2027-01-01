# ADR 0040: Public images on GHCR, scanned before the push

- Status: Accepted
- Date: 2026-12-28
- Spec: §15.8
- Changes: the rule for scan findings in §15.8, for packages in the images

## Context

Azure Container Apps needs the two images of the `Dockerfile` from a registry. The code is public, and the images hold nothing else: the installed packages, `config/` and `terrascan/`. `.dockerignore` keeps everything else out, above all `.env` and `data/`.

The spec asks for a Trivy scan, and lets every high or critical finding fail the build. A trial on 2026-12-28 found two kinds:

- Five findings in old packages that `pip` carries inside itself. Our own packages had none.
- 21 findings in packages of Debian. None had a fix, so no build could pass.

In March 2026 attackers published Trivy versions with malware, and pointed the tags of its GitHub Action to malware.

## Decision

- The job `images` of the CI builds both images on main, after all other jobs have passed. It is the only job that may write packages.
- It starts each image without a network and with read-only files, scans it, and only then pushes it to GHCR.
- The images are public. Azure needs no password to download them.
- The tag is the commit. Azure gets the digest.
- `pip` is removed from the images. Nothing is installed in them later.
- Trivy runs as a container, pinned by digest, and not as a GitHub Action. It reads the images as files. It gets no token and no access to Docker.
- A high or critical finding fails the build if a fixed version exists. Without a fix it does not. A secret in an image always fails the build.

## Alternatives considered

- **Private images:** Azure would need a token of GitHub, which is a secret that can leak and that ends. They would hide nothing, because the code is public.
- **Azure Container Registry:** works with our identities. Rejected because it costs money every month.
- **A waiver for each finding without a fix:** the list of Debian changes every week, and nobody could act on it.
- **Another base image without Debian packages:** fewer findings. Not now, because the wheel of rasterio needs a library from Debian. It can be looked at again.

## Consequences

- Findings without a fix are not visible in the CI. Once a fix appears, the next build fails.
- A new finding shows only at the next push to main.
- Dependabot does not update the digest of Trivy. That is done by hand, to a version that is at least a week old.
- An old image stays on GHCR until somebody deletes it.
