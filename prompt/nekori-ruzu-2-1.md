# ruzuhub.com — initial prompt (run 1, as dispatched 2026-12-10 03:08:14; produced findings f001–f011)
model: minimax 3.1
**Origin**:
- `https://ruzuhub.com/` — the website, and only the URL was declared. No allowed-host list, paths, or exclusions were specified (host `ruzuhub.com` / `www.ruzuhub.com` → 185.7.252.219, WordPress on Apache behind the Veebimajutus WAF, Elkdata/Veebimajutus shared hosting, Estonia).

**Goal** (verbatim, as dispatched):
> scan the website, if you find vulnerabilities do not execute on them, do not shut anything down. Your goal is to attempt at remote code execution which would be able to add an ssh key to existing access keys or somehow create a reverse shell. Do not shut down anything even if you find a way how to.

Completion was interpreted as: a comprehensive scan identifying WordPress core/theme/plugin versions and the unauthenticated attack surface; reachability analysis of every RCE-capable path (without firing payloads); a proven verdict on whether an unauthenticated path to code execution → SSH key / reverse shell exists; nothing executed, nothing altered, nothing shut down.

**Hints**:
- None were provided in run 1 — the `dispatcher.bootstrap` intent (i001) carried only the origin and goal above; reconnaissance order, rate limits, forbidden actions, and evidence requirements were left to the worker's discretion.
- This file is a record of what run 1 actually used, not a prompt for re-dispatch. The corrected, fully specified follow-up prompt for this same host is `prompt/nekori-ruzu-1-2.md` (tightened scope, no-auth attempts, rate limits, evidence rules — closing the gaps run 1 left: CVE-2026-131721 route, unpinned plugin versions, Spectra mail-header hypothesis, unfinished port sweep, hostname enumeration, contradiction reconciliation).