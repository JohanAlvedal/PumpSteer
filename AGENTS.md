# PumpSteer – Mandatory Engineering Discipline

Work on one development task at a time. Choose the simplest change that solves a verified problem. Avoid parallel changes, unrelated refactoring, and abstractions without a demonstrated need.

## Workflow

Investigate → Reproduce → Propose → Approval → Implement → Test → Review → PR → CI → Approval → Merge.

- Check the current branch, Git status, and diff. Preserve existing work.
- Before proposing changes, read the relevant code, regression tests, GitHub issues, and pull request history.
- Use `docs/ARCHITECTURE.md` for system boundaries, `docs/DECISIONS.md` for design decisions, and `docs/ROADMAP.md` for priorities. Check `docs/DEVELOPMENT_STATUS.md` and, for thermal work, `THERMAL_REVIEW.md`. Do not create competing plans.
- When practical, reproduce a bug with a regression test before fixing it. Verify that the test fails for the expected reason. Otherwise, explain how you confirmed the bug and what remains uncertain.
- Explain the cause, the smallest proposed change, affected files, and risks. Obtain approval before implementation. Always justify code removal or behavior changes in advance and obtain explicit approval.
- Approval covers only the defined change. Stop at agreed decision points. Merging and deploying to physical equipment each require separate, explicit approval.

## Preserve existing behavior

- Preserve existing features, design decisions, and integration behavior. Protect the PI controller and its integral state, braking, preheating, comfort safeguards, safe mode, and physical outputs. Keep Ohmigo’s intentional 0.1 °C resolution.
- Keep Home Assistant configuration simple. Advanced experimental settings may live in `settings.py`. Document compatibility and restart requirements. Any change that could overwrite user customizations requires an explicit design decision and a migration plan.
- Distinguish simulations from physical measurements. Simulation alone cannot establish safe operation on real equipment.

## Verification and reporting

- After code changes, run the full suite with `python -m pytest tests/`, then run `ruff check` and `ruff format --check`. Review the diff and Git status before publishing. Verify the full Python version matrix in GitHub Actions on the PR.
- Never weaken or remove safeguards or tests to make checks pass. Investigate failures and distinguish existing failures from new regressions.
- Briefly record completed work, verification results, and the next decision in `docs/DEVELOPMENT_STATUS.md`.

## Mandatory language policy

This policy applies to all current and future AI development agents working on PumpSteer.

- Use English for all code, variable and function names, comments, docstrings, log messages, documentation, commit messages, and GitHub communication, including issues, pull requests, and code reviews.
- Use Swedish for all direct communication with the project owner, including explanations, progress reports, questions, recommendations, summaries, and approval requests.
- Do not rewrite or translate existing files solely to enforce this policy without separate approval from the project owner.

## Project coordination and DotBot

- GitHub is the source of truth for project status, issues, pull requests, and development decisions.
- Codex is responsible for technical implementation, testing, and reporting.
- DotBot is the intended coordination and communication interface for the project owner.
- Keep development status concise and clearly identify decisions requiring owner approval.
- Never assume that DotBot has received a report or approval request unless delivery has been verified.
- DotBot integration must not bypass required owner approvals, CI checks, or repository protections.
