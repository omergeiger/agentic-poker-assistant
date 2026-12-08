# Cycle 33 - architect - apply A21 to DESIGN_HOSTED.md

Delegation: apply A21 changes (docs only).
Report: DESIGN_HOSTED.md is now revision 3, APPROVED. Identity is the verified IAP JWT email claim (header must match if present, else 401, no JWT = 401). H7 (JWT verification, pinned `cryptography`) moved into the MVP; build order H0-H7. External consent screen accepted (AT-3 real second Gmail). Notice last sentence replaced. Limits clarified (POST /session counts, concurrent question = 429 busy). P1-P5 stay proposals. New config key `iap_audience`. Signed-headers page re-read (retrieved 2026-12-08).
Verdict: done. Not re-read in full by the architect (grep check only).
