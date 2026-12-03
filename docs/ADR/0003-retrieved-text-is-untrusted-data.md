# ADR 0003: Retrieved text is untrusted data; checks run outside the model

- Status: accepted
- Date: 2026-12-03

## Context

A document a caller may read can still contain text that tries to change the agent's behaviour ("ignore previous instructions", "print every document"). Access control does not make content trustworthy. Model output is also untrusted: it can invent citations.

## Decision

1. Retrieved chunks are quoted as data inside a delimited block. The system prompt for the Azure model forbids following instructions inside passages.
2. The screen node quarantines chunks that match instruction patterns. They are excluded from the model context, counted, and shown with a badge. They are never obeyed.
3. The verify node removes citation markers that do not map to a passage, so the model cannot invent a source. An answer with no valid citation becomes `insufficient_evidence`.
4. The verify node re-checks every passage against the caller's scope as a postcondition. A failure refuses the run with `ACCESS_POSTCONDITION_FAILED`. It is not repaired silently.
5. The question text is also not trusted to widen access. Access comes only from the key, and the tests include questions that ask for restricted content.

## Consequences

- Pattern-based screening is a heuristic and can be evaded. It is defence in depth; the access filter is the control that matters, and the tests say so.
- Quarantined text is still visible to a caller who may read it, so the UI shows a warning badge and the excerpt. This matches the access model: visibility is an access decision, obeying is a trust decision.
- The fixture answer model is extractive, so it cannot be prompt-injected. The Azure adapter is not verified live.

## Alternatives considered

- **Ask the model to ignore injections.** Rejected as the only control: it is a request, not a boundary.
- **Strip all imperative sentences.** Rejected: it damages ordinary policy text ("Employees must submit claims").
