Feature: A bounded reading of service logs
  In order to see the lines behind a flow or a period
  As an operator
  I want log lines cut the same way as the registry reading

  The directory and the line cap live in configuration. The file of an
  instance is {service}-{id}.log, where id is the instance id without
  dashes, first 12 characters. Numeric backups ({stem}.log.N, highest N
  first) are read with the current file.

  A flow read opens each instance that has a hop on that flow. A
  matching line contains [flow=<id>]. Following lines that do not start a
  new record stay with it. Lines from every file are merged by their
  timestamp. Only the last max_lines lines are returned. truncated is
  true when some were dropped.

  A period read opens the instances in scope. A record is kept when its
  timestamp is inside [since, until). Continuations stay with that record.
  The same cap applies. There is no retained_from and no covered.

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
            filename: "[CURRENT_DIR]/observer-logs.log"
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
          max_lines: 5
      """

  Scenario: One flow returns its lines, the traceback, and the backup
    Given the file "[CURRENT_DIR]/service-logs/earthquake-feed-111111111111.log.1" contains
      """
      2026-12-04 06:10:00,000 - 111111111111 - INFO - [flow=f-1] - feed fetched
      Traceback (most recent call last):
      TimeoutError: feed down
      2026-12-04 06:09:00,000 - 111111111111 - INFO - [flow=f-old] - previous poll
      """
    Given the file "[CURRENT_DIR]/service-logs/editorial-manager-222222222222.log" contains
      """
      2026-12-04 06:10:05,000 - 222222222222 - INFO - [flow=f-1] - assessed
      2026-12-04 06:10:06,000 - 222222222222 - INFO - [flow=f-other] - another story
      """
    Given the file "[CURRENT_DIR]/service-logs/kontiki-ai-333333333333.log" contains
      """
      2026-12-04 06:10:01,000 - 333333333333 - INFO - [flow=f-1] - model running
      """
    When I call the RPC log on the service with the following arguments
      """
      {
        "_id": "f-1"
      }
      """
    Then the service calls the get_events method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_events
      """
      [
        {
          "service_name": "earthquake-feed",
          "instance_id": "111111111111",
          "timestamp": "2026-12-04T06:10:00+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "event_type": "earthquake.detected"
        },
        {
          "service_name": "editorial-manager",
          "instance_id": "222222222222",
          "timestamp": "2026-12-04T06:10:05+00:00",
          "flow_id": "f-1",
          "hop_id": "h2",
          "parent_hop_id": "h1",
          "event_type": "assess"
        },
        {
          "service_name": "kontiki-ai",
          "instance_id": "333333333333",
          "timestamp": "2026-12-04T06:10:01+00:00",
          "flow_id": "f-1",
          "hop_id": "h3",
          "event_type": "ai.run.requested"
        }
      ]
      """
    Then the RPC response is
      """
      {
        "flow_id": "f-1",
        "truncated": false,
        "lines": [
          "2026-12-04 06:10:00,000 - 111111111111 - INFO - [flow=f-1] - feed fetched",
          "Traceback (most recent call last):",
          "TimeoutError: feed down",
          "2026-12-04 06:10:01,000 - 333333333333 - INFO - [flow=f-1] - model running",
          "2026-12-04 06:10:05,000 - 222222222222 - INFO - [flow=f-1] - assessed"
        ]
      }
      """

  Scenario: The cap keeps the tail of a flow
    Given the file "[CURRENT_DIR]/service-logs/earthquake-feed-111111111111.log" contains
      """
      2026-12-04 06:09:59,000 - 111111111111 - INFO - [flow=f-1] - zero
      2026-12-04 06:10:00,000 - 111111111111 - INFO - [flow=f-1] - one
      2026-12-04 06:10:01,000 - 111111111111 - INFO - [flow=f-1] - two
      2026-12-04 06:10:02,000 - 111111111111 - INFO - [flow=f-1] - three
      2026-12-04 06:10:03,000 - 111111111111 - INFO - [flow=f-1] - four
      2026-12-04 06:10:04,000 - 111111111111 - INFO - [flow=f-1] - five
      """
    When I call the RPC log on the service with the following arguments
      """
      {
        "_id": "f-1"
      }
      """
    Then the service calls the get_events method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_events
      """
      [
        {
          "service_name": "earthquake-feed",
          "instance_id": "111111111111",
          "timestamp": "2026-12-04T06:10:00+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "event_type": "earthquake.detected"
        }
      ]
      """
    Then the RPC response is
      """
      {
        "flow_id": "f-1",
        "truncated": true,
        "lines": [
          "2026-12-04 06:10:00,000 - 111111111111 - INFO - [flow=f-1] - one",
          "2026-12-04 06:10:01,000 - 111111111111 - INFO - [flow=f-1] - two",
          "2026-12-04 06:10:02,000 - 111111111111 - INFO - [flow=f-1] - three",
          "2026-12-04 06:10:03,000 - 111111111111 - INFO - [flow=f-1] - four",
          "2026-12-04 06:10:04,000 - 111111111111 - INFO - [flow=f-1] - five"
        ]
      }
      """

  Scenario: An unknown flow returns no lines
    When I call the RPC log on the service with the following arguments
      """
      {
        "_id": "missing"
      }
      """
    Then the service calls the get_events method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_events
      """
      [
        {
          "service_name": "earthquake-feed",
          "instance_id": "111111111111",
          "timestamp": "2026-12-04T06:10:00+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "event_type": "earthquake.detected"
        }
      ]
      """
    Then the RPC response is
      """
      {
        "flow_id": "missing",
        "truncated": false,
        "lines": []
      }
      """

  Scenario: A period keeps the scope and the window
    Given the file "[CURRENT_DIR]/service-logs/earthquake-feed-111111111111.log" contains
      """
      2026-12-04 05:59:00,000 - 111111111111 - INFO - [flow=f-early] - too early
      2026-12-04 06:10:00,000 - 111111111111 - INFO - [flow=f-1] - feed fetched
      Traceback (most recent call last):
      TimeoutError: feed down
      2026-12-04 07:00:00,000 - 111111111111 - INFO - [flow=f-late] - on the bound
      """
    Given the file "[CURRENT_DIR]/service-logs/editorial-manager-222222222222.log" contains
      """
      2026-12-04 06:10:05,000 - 222222222222 - INFO - [flow=f-1] - other group
      """
    Given the file "[CURRENT_DIR]/service-logs/kontiki-ai-333333333333.log" contains
      """
      2026-12-04 06:10:01,000 - 333333333333 - INFO - [flow=f-1] - model running
      """
    When I call the RPC logs on the service with the following arguments
      """
      {
        "scope": {"kind": "group", "name": "earth"},
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00"
      }
      """
    Then the service calls the get_services method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_services
      """
      {
        "earthquake-feed": {
          "111111111111": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "earthquake-feed",
              "instance_id": "111111111111",
              "group": "earth",
              "service_version": "1.4.0",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        },
        "editorial-manager": {
          "222222222222": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "editorial-manager",
              "instance_id": "222222222222",
              "group": "editorial",
              "service_version": "0.4.0",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        },
        "kontiki-ai": {
          "333333333333": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "kontiki-ai",
              "instance_id": "333333333333",
              "group": "editorial",
              "service_version": "0.2.0",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        }
      }
      """
    Then the RPC response is
      """
      {
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00",
        "truncated": false,
        "lines": [
          "2026-12-04 06:10:00,000 - 111111111111 - INFO - [flow=f-1] - feed fetched",
          "Traceback (most recent call last):",
          "TimeoutError: feed down"
        ]
      }
      """
