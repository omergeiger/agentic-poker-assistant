# Cycle 34 - architect - H1 + H7 review

Verdict: approved, no deviations from rev 3. Note 13.1 added to DESIGN_HOSTED.md.
Non-blocking follow-ups: (1) catch JwtError per key in JWK parsing; (2) reject NaN/Infinity exp/iat; (3) identity_mismatch trace outside lock may carry another user, and /session/end and /memory records lack `user` (handle in H2); (4) format check for iap_audience; (5) 5-minute retry block after first failed key fetch is by design.
H1 hosted /chat accepts client session ids until H2; must not ship before H2.
