# Changelog

## [Unreleased]

A run stores the mission read at launch and the Markdown synthesis. The model returns `synthesis`. `get_report` includes `prompt`. The input is the frame of the run. `list_reports` and `get_report` are tools the model calls when the prompt asks.

## [0.6.0] - 2026-12-06

`app.ai.preamble` is read on every run and placed before the mission. The mission is `app.ai.prompt` for an auto run, and the `instructions` argument of `analyze` for a manual run. Reference texts are `prompts/preamble.md` and `prompts/reading.md`, with French equivalents `prompts/preamble_fr.md` and `prompts/reading_fr.md`.

## [0.5.0] - 2026-12-06

`analyze` accepts optional `additional_instructions`, appended to the prompt for that run.

## [0.4.0] - 2026-12-06

Registry reads keep every service and every hop. Scope and period still apply. The context body and the failed-message body stay out.

A report is the synthesis and that run’s note edits. Observations are not part of the result, and `get_notes` is not exposed. A successful auto still applies `note_edits` and the next run receives the page in its input.

## [0.3.0] - 2026-12-06

`log` returns the lines of one flow (`_id`). `logs` returns the lines of a scope over `[since, until)`. Both read `app.logs.directory`, keep the last `app.logs.max_lines` lines, and set `truncated` when the cap drops some.

## [0.2.1] - 2026-12-06

RPC `flow` takes `_id`. `Messenger.call` reserves the keyword `flow_id` for the tracing header, so a tool call under that name reached the handler with an empty body and was recorded on the inspected flow.

Each run records `instructions` and `input` with `add_context` on the `analyze` or `auto` hop, so KontikiTUI can show them.

## [0.2.0] - 2026-12-05

First public release. Requires Kontiki `==2.7.0`.

Cron (`auto`) and RPC `analyze` (`manual`) open a session to `kontiki-ai`, store
reports in SQLite, and apply note edits only on successful auto runs. Exposes
bounded Registry reads as tools and journal RPCs for KontikiTUI AI Reports.
