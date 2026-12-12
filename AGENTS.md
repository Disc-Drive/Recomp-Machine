# Software wording rules

These rules apply to all user-facing copy in this project, including labels, buttons, notifications, dialogs, tooltips, errors, status messages and installer text.

- Use plain, direct wording.
- Never use parentheses in application copy.
- Never use em dashes or en dashes in application copy.
- Never use emojis.
- Keep success messages short. Use "Settings saved", not explanations of storage or implementation.
- Do not narrate routine internal behavior or explain obvious actions.
- Keep technical details in diagnostic logs when they are not needed in the main interface.
- Preserve meaningful warnings and actionable error messages. Do not remove information needed to make an informed decision.
- Do not alter programming syntax, file paths, commands, JSON, regexes, source code, or verbatim third-party diagnostics to satisfy prose rules.
- Review all new or changed user-facing strings before committing. Do not introduce new wording that violates these rules.

## Startup and dependency prompts

- Never show a dependency download prompt when opening the application, including first launch.
- Never start dependency downloads or change the selected tab on application startup.
- Offer to install missing dependencies only after the user starts an operation that needs them or explicitly requests setup.
- Install only the tools needed by that operation. Reuse installed tools when possible.
- If declined, return without starting the operation. After successful setup, continue the requested operation.

## Release validation

- Compile every Python source file and run the unit test suite before publishing a release. Check the exact committed source, not just a draft.
- Do not claim tests passed unless they were executed. Report any environment limitations.

- Always permit closing the application. Cancel active work automatically and clean up application-owned subprocesses. Never require a separate cancel action before closing.
