# GroundX mockups (design reference for Phase 9)

These files are the approved mockups, exported from the design canvas. They are **reference only**: do not
ship or import them. Each `.dc.html` file is one screen written as HTML with **inline styles**, so the exact
colours, spacing, radii, font sizes and layout can be read straight from the markup. Sample data in
`renderVals()` (scores, counts, provider rows) is illustrative, not real.

| File | Screen | Built in |
| --- | --- | --- |
| Main.dc.html | Chat: sidebar, answer with citations, "How this was answered" trace, rewritten follow-up, sources panel, composer | 9A |
| SignIn.dc.html | Sign in (GitHub + email), account benefits panel | 9A |
| Landing.dc.html | Public landing page | 9B |
| Admin.dc.html | Admin: provider health, feedback triage, rate limits | 9B |
| Voice.dc.html | Voice mode | Phase 10 |

Ignore the `<x-dc>`, `<helmet>`, `<sc-for>`, `<sc-if>` wrappers and the `DCLogic` script: they belong to the
design tool. Translate the markup into React components that use the design tokens.
