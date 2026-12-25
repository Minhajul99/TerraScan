# Vulnerability waivers

Known vulnerabilities that a CI scan ignores (spec §15.8). Each one needs a reason and an expiry date. After that date, update the package or decide again.

| Vulnerability | Package | Where | Why it is no risk here | Expires |
|---|---|---|---|---|
| CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9) | pillow 13.0.0 | `requirements-explain-lock.txt` | A division in `ImageMath` can crash the process on a crafted image. Pillow is only there because torchvision needs it. The explain service never uses it to open an image, and it gets no files from users. There is no fixed version yet. | 2027-01-31 |
