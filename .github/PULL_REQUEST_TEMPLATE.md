## What changed?

Describe the player-visible change or the experiment and its hypothesis.

## Verification

- [ ] Ran `python -m ruff check src tests` and `python -m pytest -q`.
- [ ] Ran the affected stage with `python -m trust_issues --level 4 --bot` or the relevant controller.
- [ ] For controller changes, reported checkpoint, seeds, first-attempt clears and failures per stage.
- [ ] For standalone RL, confirmed the controller receives no planner actions or path.
- [ ] Documented new assets and any permission or attribution requirements.
