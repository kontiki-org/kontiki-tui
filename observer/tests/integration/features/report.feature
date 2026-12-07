Feature: A finished run is a report
  In order to read a prompt, a synthesis, or a failure
  As an operator
  I want the journal to keep one full report per run

  The report stores the mission of the run and the token total of the
  terminal event. The preamble is not stored. A run with no total stores null.
  A refused result is stored as failed and its synthesis is empty.
  [RUN_ID] is the id just returned by analyze.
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
            filename: "[CURRENT_DIR]/observer-report.log"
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

  Scenario: A completed manual run stores the prompt and the synthesis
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
        "id": "[RUN_ID]"
      }
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID]",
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
        "ref": "[RUN_ID]",
        "result": {
          "synthesis": "Earth a suivi le rythme. Aucun trou de données."
        },
        "usage": {
          "tokens": {
            "total": 18420
          }
        }
      }
      """
    When I call the RPC get_report on the service with the following arguments
      """
      {
        "run_id": "[RUN_ID]"
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID]",
        "at": "[TIMESTAMP]",
        "origin": "manual",
        "scope": {"kind": "group", "name": "earth"},
        "window": "24h",
        "status": "ready",
        "synthesis": "Earth a suivi le rythme. Aucun trou de données.",
        "prompt": "Lis le mesh.",
        "tokens": 18420,
        "code": null,
        "message": null
      }
      """
  Scenario: An AI failure stores the code and leaves the synthesis empty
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
        "id": "[RUN_ID]"
      }
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID]",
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
    When kontiki-ai returns the ai.run.failed event on the session with the following payload
      """
      {
        "ref": "[RUN_ID]",
        "code": "MAX_RUN_SECONDS",
        "message": "Run time limit exceeded: 180s",
        "usage": {
          "tokens": {
            "total": 3104
          }
        }
      }
      """
    When I call the RPC get_report on the service with the following arguments
      """
      {
        "run_id": "[RUN_ID]"
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID]",
        "at": "[TIMESTAMP]",
        "origin": "manual",
        "scope": {"kind": "group", "name": "earth"},
        "window": "24h",
        "status": "failed",
        "synthesis": null,
        "prompt": "Lis le mesh.",
        "tokens": 3104,
        "code": "MAX_RUN_SECONDS",
        "message": "Run time limit exceeded: 180s"
      }
      """

  Scenario: A later failure does not replace a ready report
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
        "id": "[RUN_ID]"
      }
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID]",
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
        "ref": "[RUN_ID]",
        "result": {
          "synthesis": "Rien à signaler."
        }
      }
      """
    When kontiki-ai returns the ai.run.failed event on the session with the following payload
      """
      {
        "ref": "[RUN_ID]",
        "code": "MAX_RUN_SECONDS",
        "message": "Run time limit exceeded: 180s"
      }
      """
    When I call the RPC get_report on the service with the following arguments
      """
      {
        "run_id": "[RUN_ID]"
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID]",
        "at": "[TIMESTAMP]",
        "origin": "manual",
        "scope": {"kind": "group", "name": "earth"},
        "window": "24h",
        "status": "ready",
        "synthesis": "Rien à signaler.",
        "prompt": "Lis le mesh.",
        "tokens": null,
        "code": null,
        "message": null
      }
      """

  Scenario: A terminal for an unknown ref leaves the pending run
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
        "id": "[RUN_ID]"
      }
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID]",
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
        "ref": "not-a-run",
        "result": {
          "synthesis": "Rien à signaler."
        }
      }
      """
    When I call the RPC get_report on the service with the following arguments
      """
      {
        "run_id": "[RUN_ID]"
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID]",
        "at": "[TIMESTAMP]",
        "origin": "manual",
        "scope": {"kind": "group", "name": "earth"},
        "window": "24h",
        "status": "pending",
        "synthesis": null,
        "prompt": "Lis le mesh.",
        "tokens": null,
        "code": null,
        "message": null
      }
      """


  Scenario: An empty synthesis fails the run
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
        "id": "[RUN_ID]"
      }
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID]",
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
        "ref": "[RUN_ID]",
        "result": {
          "synthesis": ""
        }
      }
      """
    When I call the RPC get_report on the service with the following arguments
      """
      {
        "run_id": "[RUN_ID]"
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID]",
        "at": "[TIMESTAMP]",
        "origin": "manual",
        "scope": {"kind": "group", "name": "earth"},
        "window": "24h",
        "status": "failed",
        "synthesis": null,
        "prompt": "Lis le mesh.",
        "tokens": null,
        "code": "UNUSABLE_RESULT",
        "message": "Synthesis is empty."
      }
      """
