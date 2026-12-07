Feature: The auto reading follows the last ready run
  In order to read the mesh on a schedule without skipping a failed window
  As an operator
  I want each auto run to start where the previous ready auto ended

  One auto runs at a time. A manual run may run during it and does not move
  this cursor. The first auto sets since to the oldest registry event.
  An empty tracker leaves since empty.
  The published instructions are the preamble file, a blank line, then the
  prompt file. Both files are read again for each run. The report stores the
  prompt file as it was read for that run. The preamble is not stored.
  [RUN_ID:first], [RUN_ID:second] and [RUN_ID:third] are the refs of the
  ai.run.requested events in that order.
  [UNTIL:first] is the until of the first auto run. Later payloads that repeat
  it are that same instant. [UNTIL:second] and [UNTIL:third] are the same for
  their own runs.
  [TIMESTAMP] is a present, non-empty instant.
  [SINCE:24h] is twenty-four hours before the until of the same input.

  Background:
    Given the file "[CURRENT_DIR]/prompts/preamble.md" contains
      """
      En markdown.
      """
    Given the file "[CURRENT_DIR]/prompts/reading.md" contains
      """
      Lis le mesh.
      """
    Given the service is running with the following configuration
      """
      kontiki:
        amqp:
          url: amqp://guest:guest@localhost/
        http:
          disable: true
        registration:
          disable: true
        peers:
          ai: kontiki-ai
      logging:
        version: 1
        disable_existing_loggers: false
        formatters:
          default:
            format: "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        handlers:
          file:
            class: logging.FileHandler
            formatter: default
            filename: "[CURRENT_DIR]/observer-auto.log"
            level: INFO
        root:
          level: DEBUG
          handlers:
            - file
      app:
        sqlite_path: "[CURRENT_DIR]/observer.sqlite"
        cron: "0 0 1 1 *"
        ai:
          preamble: "[CURRENT_DIR]/prompts/preamble.md"
          prompt: "[CURRENT_DIR]/prompts/reading.md"
          profile: ops
        run_timeout_seconds: 900
        recover_interval_seconds: 3600
        logs:
          directory: "[CURRENT_DIR]/service-logs"
          max_lines: 4
      """

  Scenario: A failed auto does not advance the cursor
    When the reading cron runs
    Then the service calls the get_events method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_events
      """
      [
        {
          "timestamp": "2026-12-04T05:00:00+00:00"
        }
      ]
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:first]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "auto",
          "scope": {"kind": "system"},
          "since": "2026-12-04T05:00:00+00:00",
          "until": "[UNTIL:first]"
        },
        "response_schema": {
          "type": "object",
          "additionalProperties": false,
          "required": ["synthesis"],
          "properties": {
            "synthesis": {"type": "string", "minLength": 1}
          }
        }
      }
      """
    When kontiki-ai returns the ai.run.completed event on the session with the following payload
      """
      {
        "ref": "[RUN_ID:first]",
        "result": {
          "synthesis": "Rien à signaler."
        }
      }
      """
    When the reading cron runs
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:second]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "auto",
          "scope": {"kind": "system"},
          "since": "[UNTIL:first]",
          "until": "[UNTIL:second]"
        },
        "response_schema": {
          "type": "object",
          "additionalProperties": false,
          "required": ["synthesis"],
          "properties": {
            "synthesis": {"type": "string", "minLength": 1}
          }
        }
      }
      """
    When kontiki-ai returns the ai.run.failed event on the session with the following payload
      """
      {
        "ref": "[RUN_ID:second]",
        "code": "MAX_RUN_SECONDS",
        "message": "Run time limit exceeded: 180s"
      }
      """
    When the reading cron runs
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:third]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "auto",
          "scope": {"kind": "system"},
          "since": "[UNTIL:first]",
          "until": "[UNTIL:third]"
        },
        "response_schema": {
          "type": "object",
          "additionalProperties": false,
          "required": ["synthesis"],
          "properties": {
            "synthesis": {"type": "string", "minLength": 1}
          }
        }
      }
      """
    When I call the RPC list_reports on the service with the following arguments
      """
      {}
      """
    Then the RPC response is
      """
      [
        {
          "id": "[RUN_ID:third]",
          "at": "[TIMESTAMP]",
          "origin": "auto",
          "scope": {"kind": "system"},
          "window": null,
          "status": "pending",
          "prompt": "Lis le mesh.",
          "tokens": null
        },
        {
          "id": "[RUN_ID:second]",
          "at": "[TIMESTAMP]",
          "origin": "auto",
          "scope": {"kind": "system"},
          "window": null,
          "status": "failed",
          "prompt": "Lis le mesh.",
          "tokens": null
        },
        {
          "id": "[RUN_ID:first]",
          "at": "[TIMESTAMP]",
          "origin": "auto",
          "scope": {"kind": "system"},
          "window": null,
          "status": "ready",
          "prompt": "Lis le mesh.",
          "tokens": null
        }
      ]
      """
    When I call the RPC get_report on the service with the following arguments
      """
      {
        "run_id": "[RUN_ID:second]"
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID:second]",
        "at": "[TIMESTAMP]",
        "origin": "auto",
        "scope": {"kind": "system"},
        "window": null,
        "status": "failed",
        "synthesis": null,
        "prompt": "Lis le mesh.",
        "tokens": null,
        "code": "MAX_RUN_SECONDS",
        "message": "Run time limit exceeded: 180s"
      }
      """

  Scenario: A second auto does not start while one is pending
    When the reading cron runs
    Then the service calls the get_events method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_events
      """
      [
        {
          "timestamp": "2026-12-04T05:00:00+00:00"
        }
      ]
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:first]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "auto",
          "scope": {"kind": "system"},
          "since": "2026-12-04T05:00:00+00:00",
          "until": "[UNTIL:first]"
        },
        "response_schema": {
          "type": "object",
          "additionalProperties": false,
          "required": ["synthesis"],
          "properties": {
            "synthesis": {"type": "string", "minLength": 1}
          }
        }
      }
      """
    When the reading cron runs
    Then the service does not publish an ai.run.requested event
    When I call the RPC list_reports on the service with the following arguments
      """
      {}
      """
    Then the RPC response is
      """
      [
        {
          "id": "[RUN_ID:first]",
          "at": "[TIMESTAMP]",
          "origin": "auto",
          "scope": {"kind": "system"},
          "window": null,
          "status": "pending",
          "prompt": "Lis le mesh.",
          "tokens": null
        }
      ]
      """

  Scenario: A manual run does not move the auto cursor
    When the reading cron runs
    Then the service calls the get_events method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_events
      """
      [
        {
          "timestamp": "2026-12-04T05:00:00+00:00"
        }
      ]
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:auto]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "auto",
          "scope": {"kind": "system"},
          "since": "2026-12-04T05:00:00+00:00",
          "until": "[UNTIL:auto]"
        },
        "response_schema": {
          "type": "object",
          "additionalProperties": false,
          "required": ["synthesis"],
          "properties": {
            "synthesis": {"type": "string", "minLength": 1}
          }
        }
      }
      """
    When kontiki-ai returns the ai.run.completed event on the session with the following payload
      """
      {
        "ref": "[RUN_ID:auto]",
        "result": {
          "synthesis": "Rien à signaler."
        }
      }
      """
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "group", "name": "earth"},
        "window": "24h",
        "instructions": "Lis le mesh."
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID:manual]"
      }
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:manual]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "manual",
          "scope": {"kind": "group", "name": "earth"},
          "window": "24h",
          "since": "[SINCE:24h]",
          "until": "[TIMESTAMP]"
        },
        "response_schema": {
          "type": "object",
          "additionalProperties": false,
          "required": ["synthesis"],
          "properties": {
            "synthesis": {"type": "string", "minLength": 1}
          }
        }
      }
      """
    When kontiki-ai returns the ai.run.completed event on the session with the following payload
      """
      {
        "ref": "[RUN_ID:manual]",
        "result": {
          "synthesis": "Lecture du groupe."
        }
      }
      """
    When the reading cron runs
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:next]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "auto",
          "scope": {"kind": "system"},
          "since": "[UNTIL:auto]",
          "until": "[UNTIL:next]"
        },
        "response_schema": {
          "type": "object",
          "additionalProperties": false,
          "required": ["synthesis"],
          "properties": {
            "synthesis": {"type": "string", "minLength": 1}
          }
        }
      }
      """

  Scenario: The prompt file is read again for the next auto
    When the reading cron runs
    Then the service calls the get_events method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_events
      """
      [
        {
          "timestamp": "2026-12-04T05:00:00+00:00"
        }
      ]
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:first]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "auto",
          "scope": {"kind": "system"},
          "since": "2026-12-04T05:00:00+00:00",
          "until": "[UNTIL:first]"
        },
        "response_schema": {
          "type": "object",
          "additionalProperties": false,
          "required": ["synthesis"],
          "properties": {
            "synthesis": {"type": "string", "minLength": 1}
          }
        }
      }
      """
    When kontiki-ai returns the ai.run.completed event on the session with the following payload
      """
      {
        "ref": "[RUN_ID:first]",
        "result": {
          "synthesis": "Rien à signaler."
        }
      }
      """
    Given the file "[CURRENT_DIR]/prompts/reading.md" contains
      """
      Relis.
      """
    When the reading cron runs
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:second]",
        "profile": "ops",
        "instructions": "En markdown.\n\nRelis.",
        "input": {
          "origin": "auto",
          "scope": {"kind": "system"},
          "since": "[UNTIL:first]",
          "until": "[UNTIL:second]"
        },
        "response_schema": {
          "type": "object",
          "additionalProperties": false,
          "required": ["synthesis"],
          "properties": {
            "synthesis": {"type": "string", "minLength": 1}
          }
        }
      }
      """
    When I call the RPC get_report on the service with the following arguments
      """
      {
        "run_id": "[RUN_ID:first]"
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID:first]",
        "at": "[TIMESTAMP]",
        "origin": "auto",
        "scope": {"kind": "system"},
        "window": null,
        "status": "ready",
        "synthesis": "Rien à signaler.",
        "prompt": "Lis le mesh.",
        "tokens": null,
        "code": null,
        "message": null
      }
      """
    When I call the RPC get_report on the service with the following arguments
      """
      {
        "run_id": "[RUN_ID:second]"
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID:second]",
        "at": "[TIMESTAMP]",
        "origin": "auto",
        "scope": {"kind": "system"},
        "window": null,
        "status": "pending",
        "synthesis": null,
        "prompt": "Relis.",
        "tokens": null,
        "code": null,
        "message": null
      }
      """

  Scenario: An empty tracker leaves the first auto since empty
    When the reading cron runs
    Then the service calls the get_events method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_events
      """
      []
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:first]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "auto",
          "scope": {"kind": "system"},
          "since": null,
          "until": "[UNTIL:first]"
        },
        "response_schema": {
          "type": "object",
          "additionalProperties": false,
          "required": ["synthesis"],
          "properties": {
            "synthesis": {"type": "string", "minLength": 1}
          }
        }
      }
      """
