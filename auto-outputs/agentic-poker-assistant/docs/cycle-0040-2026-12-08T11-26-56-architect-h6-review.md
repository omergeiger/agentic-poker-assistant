# Cycle 40 - architect - H6 and H5 follow-up review

Verdict: approved, no blocking items. H6 and H5 follow-ups conform to DESIGN_HOSTED.md (notice 7.1, CSP 12.1, IAP identity first, no new dependency, no login code, XSS and CSRF checks). H6 tests re-run: 24 passed, 1 skipped.

Edits: DESIGN_HOSTED.md 13.1 status entry; AC-46 wording fixed.

Non-blocking follow-ups:
1. Add ev.isComposing guard to Enter-to-send (IME).
2. HEAD / not served (ignore).
3. Human opens the page once at AT-3/AT-4 to confirm notice bar and rendered reply (JS not browser-tested).
4. TEST_PLAN line 19 bare pytest (fixed by QA).
