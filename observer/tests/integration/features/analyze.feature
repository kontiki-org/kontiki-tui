Feature: Start a manual reading
  In order to ask for one reading
  As an operator
  I want analyze to return a run id and publish that run on a session

  [RUN_ID] is the id just returned by analyze and the ref of the
  ai.run.requested event just published.
  [TIMESTAMP] is a present, non-empty instant.
  [SINCE:1h] is one hour before the until of the same input.
  [SINCE:6h] is six hours before that until.
  [SINCE:24h] is twenty-four hours before that until.
  [SINCE:7d] is seven days before that until.
  The published instructions are the preamble file, a blank line, then the
  instructions of this call. The prompt file is not used. The report stores
  the instructions of the call.
  A tag session_unavailable makes kontiki-ai refuse the session.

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
            filename: "[CURRENT_DIR]/observer-analyze.log"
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

  Scenario Outline: A manual run returns its id and stays pending
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "group", "name": "earth"},
        "window": "<window>",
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
          "window": "<window>",
          "since": "<since>",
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
    When I call the RPC list_reports on the service with the following arguments
      """
      {}
      """
    Then the RPC response is
      """
      [
        {
          "id": "[RUN_ID]",
          "at": "[TIMESTAMP]",
          "origin": "manual",
          "scope": {"kind": "group", "name": "earth"},
          "window": "<window>",
          "status": "pending",
          "prompt": "Lis le mesh.",
          "tokens": null
        }
      ]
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
        "window": "<window>",
        "status": "pending",
        "synthesis": null,
        "prompt": "Lis le mesh.",
        "tokens": null,
        "code": null,
        "message": null
      }
      """

    Examples:
      | window | since        |
      | 1h     | [SINCE:1h]   |
      | 6h     | [SINCE:6h]   |
      | 24h    | [SINCE:24h]  |
      | 7d     | [SINCE:7d]   |

  Scenario: A system scope and a service scope each open their own run
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "system"},
        "window": "24h",
        "instructions": "Lis le mesh."
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID:system]"
      }
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:system]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "manual",
          "scope": {"kind": "system"},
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
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "service", "name": "earthquake-feed"},
        "window": "24h",
        "instructions": "Lis le mesh."
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID:service]"
      }
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:service]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "manual",
          "scope": {"kind": "service", "name": "earthquake-feed"},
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
    When I call the RPC list_reports on the service with the following arguments
      """
      {}
      """
    Then the RPC response is
      """
      [
        {
          "id": "[RUN_ID:service]",
          "at": "[TIMESTAMP]",
          "origin": "manual",
          "scope": {"kind": "service", "name": "earthquake-feed"},
          "window": "24h",
          "status": "pending",
          "prompt": "Lis le mesh.",
          "tokens": null
        },
        {
          "id": "[RUN_ID:system]",
          "at": "[TIMESTAMP]",
          "origin": "manual",
          "scope": {"kind": "system"},
          "window": "24h",
          "status": "pending",
          "prompt": "Lis le mesh.",
          "tokens": null
        }
      ]
      """

  Scenario: Manual instructions replace the prompt
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "group", "name": "earth"},
        "window": "24h",
        "instructions": "Le délai a-t-il doublé ?"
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
        "instructions": "En markdown.\n\nLe délai a-t-il doublé ?",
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
        "prompt": "Le délai a-t-il doublé ?",
        "tokens": null,
        "code": null,
        "message": null
      }
      """

  Scenario: The preamble file is read again for the next run
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "group", "name": "earth"},
        "window": "1h",
        "instructions": "Lis le mesh."
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID:first]"
      }
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:first]",
        "profile": "ops",
        "instructions": "En markdown.\n\nLis le mesh.",
        "input": {
          "origin": "manual",
          "scope": {"kind": "group", "name": "earth"},
          "window": "1h",
          "since": "[SINCE:1h]",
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
    Given the file "[CURRENT_DIR]/prompts/preamble.md" contains
      """
      Encore.
      """
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "group", "name": "earth"},
        "window": "1h",
        "instructions": "Lis le mesh."
      }
      """
    Then the RPC response is
      """
      {
        "id": "[RUN_ID:second]"
      }
      """
    Then the service opens a session to kontiki-ai and publishes the ai.run.requested event with the following payload
      """
      {
        "ref": "[RUN_ID:second]",
        "profile": "ops",
        "instructions": "Encore.\n\nLis le mesh.",
        "input": {
          "origin": "manual",
          "scope": {"kind": "group", "name": "earth"},
          "window": "1h",
          "since": "[SINCE:1h]",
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

  Scenario: An unknown window does not start a run
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "group", "name": "earth"},
        "window": "2h",
        "instructions": "Lis le mesh."
      }
      """
    Then the RPC call fails with a INVALID_ARGUMENT
      """
      {
        "code": "INVALID_ARGUMENT",
        "message": "Invalid argument"
      }
      """
    Then the service does not publish an ai.run.requested event
    When I call the RPC list_reports on the service with the following arguments
      """
      {}
      """
    Then the RPC response is
      """
      []
      """

  Scenario: A group scope without a name does not start a run
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "group"},
        "window": "24h",
        "instructions": "Lis le mesh."
      }
      """
    Then the RPC call fails with a INVALID_ARGUMENT
      """
      {
        "code": "INVALID_ARGUMENT",
        "message": "Invalid argument"
      }
      """
    Then the service does not publish an ai.run.requested event
    When I call the RPC list_reports on the service with the following arguments
      """
      {}
      """
    Then the RPC response is
      """
      []
      """

  Scenario: A system scope does not take a name
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "system", "name": "mesh"},
        "window": "24h",
        "instructions": "Lis le mesh."
      }
      """
    Then the RPC call fails with a INVALID_ARGUMENT
      """
      {
        "code": "INVALID_ARGUMENT",
        "message": "Invalid argument"
      }
      """
    Then the service does not publish an ai.run.requested event
    When I call the RPC list_reports on the service with the following arguments
      """
      {}
      """
    Then the RPC response is
      """
      []
      """

  @session_unavailable
  Scenario: No report is stored when kontiki-ai does not accept the session
    When I call the RPC analyze on the service with the following arguments
      """
      {
        "scope": {"kind": "group", "name": "earth"},
        "window": "24h",
        "instructions": "Lis le mesh."
      }
      """
    Then the RPC call fails
    Then the service does not publish an ai.run.requested event
    When I call the RPC list_reports on the service with the following arguments
      """
      {}
      """
    Then the RPC response is
      """
      []
      """
