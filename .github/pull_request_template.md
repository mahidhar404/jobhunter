## Summary

-

## Test plan

- [ ] `./scripts/run_critical_tests.sh` (or the checks GitHub runs on this PR)
- [ ] No secrets, `.env`, credentials, profiles, resumes, logs, listings, or `*.db` in the diff
- [ ] Does not submit an application, solve a CAPTCHA, or guess EEO / work-auth

Merge to `main` deploys to the Orange Pi within about 3 minutes. Do not scp over prod unless deploy is paused and Yogesh asked.
