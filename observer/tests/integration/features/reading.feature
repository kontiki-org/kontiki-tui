Feature: A bounded reading of the registry
  In order to give the model a period it can actually survey
  As an operator
  I want each reading RPC to cut the registry and say whether the period is covered

  retained_from is the oldest event timestamp in the tracker, before any
  scope filter. covered is false when retained_from is missing or later than
  since. A null since starts at retained_from. A group is the registration
  group from get_services. A flow stays whole when one of its hops is in
  the scope. The context body is not returned. Failed queues return a count,
  not the message body.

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
            filename: "[CURRENT_DIR]/observer-reading.log"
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

  Scenario: A group census drops other groups and the entrypoint catalogue
    When I call the RPC census on the service with the following arguments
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
          "eq-1": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "earthquake-feed",
              "instance_id": "eq-1",
              "group": "earth",
              "service_version": "1.4.0",
              "kontiki_version": "2.7.0",
              "entrypoints": [
                {"type": "event", "name": "earthquake.detected", "mode": "competing"}
              ]
            }
          },
          "eq-2": {
            "status": "degraded",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": "feed slow",
            "metadata": {
              "service_name": "earthquake-feed",
              "instance_id": "eq-2",
              "group": "earth",
              "service_version": "1.3.0",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        },
        "editorial-manager": {
          "ed-1": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "editorial-manager",
              "instance_id": "ed-1",
              "group": "editorial",
              "service_version": "0.4.0",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        }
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
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T05:00:00+00:00",
          "flow_id": "f-old",
          "hop_id": "h-old",
          "event_type": "earthquake.detected"
        }
      ]
      """
    Then the RPC response is
      """
      {
        "retained_from": "2026-12-04T05:00:00+00:00",
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00",
        "covered": true,
        "instances": [
          {
            "service": "earthquake-feed",
            "instance_id": "eq-1",
            "group": "earth",
            "status": "active",
            "degraded_reason": null,
            "service_version": "1.4.0",
            "kontiki_version": "2.7.0"
          },
          {
            "service": "earthquake-feed",
            "instance_id": "eq-2",
            "group": "earth",
            "status": "degraded",
            "degraded_reason": "feed slow",
            "service_version": "1.3.0",
            "kontiki_version": "2.7.0"
          }
        ]
      }
      """

  Scenario: A system census returns every registered service
    When I call the RPC census on the service with the following arguments
      """
      {
        "scope": {"kind": "system"},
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
          "eq-1": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "earthquake-feed",
              "instance_id": "eq-1",
              "group": "earth",
              "service_version": "1.4.0",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        },
        "kontiki-ai": {
          "ai-1": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "kontiki-ai",
              "instance_id": "ai-1",
              "group": "platform",
              "service_version": "0.3.1",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        },
        "kontiki-observer": {
          "ob-1": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "kontiki-observer",
              "instance_id": "ob-1",
              "group": "platform",
              "service_version": "0.1.0",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        }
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
          "timestamp": "2026-12-04T05:00:00+00:00",
          "flow_id": "f-old",
          "hop_id": "h-old",
          "event_type": "earthquake.detected"
        }
      ]
      """
    Then the RPC response is
      """
      {
        "retained_from": "2026-12-04T05:00:00+00:00",
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00",
        "covered": true,
        "instances": [
          {
            "service": "earthquake-feed",
            "instance_id": "eq-1",
            "group": "earth",
            "status": "active",
            "degraded_reason": null,
            "service_version": "1.4.0",
            "kontiki_version": "2.7.0"
          },
          {
            "service": "kontiki-ai",
            "instance_id": "ai-1",
            "group": "platform",
            "status": "active",
            "degraded_reason": null,
            "service_version": "0.3.1",
            "kontiki_version": "2.7.0"
          },
          {
            "service": "kontiki-observer",
            "instance_id": "ob-1",
            "group": "platform",
            "status": "active",
            "degraded_reason": null,
            "service_version": "0.1.0",
            "kontiki_version": "2.7.0"
          }
        ]
      }
      """

  Scenario: Covered is false when the tracker starts after since
    When I call the RPC census on the service with the following arguments
      """
      {
        "scope": {"kind": "service", "name": "earthquake-feed"},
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
          "eq-1": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "earthquake-feed",
              "instance_id": "eq-1",
              "group": "earth",
              "service_version": "1.4.0",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        }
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
          "timestamp": "2026-12-04T06:30:00+00:00",
          "flow_id": "f-late",
          "hop_id": "h-late",
          "event_type": "earthquake.detected"
        }
      ]
      """
    Then the RPC response is
      """
      {
        "retained_from": "2026-12-04T06:30:00+00:00",
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00",
        "covered": false,
        "instances": [
          {
            "service": "earthquake-feed",
            "instance_id": "eq-1",
            "group": "earth",
            "status": "active",
            "degraded_reason": null,
            "service_version": "1.4.0",
            "kontiki_version": "2.7.0"
          }
        ]
      }
      """

  Scenario: Covered is false when the tracker is empty
    When I call the RPC exceptions on the service with the following arguments
      """
      {
        "scope": {"kind": "system"},
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00"
      }
      """
    Then the service calls the get_exceptions method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_exceptions
      """
      []
      """
    Then the service calls the get_events method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_events
      """
      []
      """
    Then the RPC response is
      """
      {
        "retained_from": null,
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00",
        "covered": false,
        "exceptions": []
      }
      """

  Scenario: Exceptions keep one service inside the period
    When I call the RPC exceptions on the service with the following arguments
      """
      {
        "scope": {"kind": "service", "name": "earthquake-feed"},
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00"
      }
      """
    Then the service calls the get_exceptions method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_exceptions
      """
      [
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "exception_type": "TimeoutError",
          "message": "feed down",
          "timestamp": "2026-12-04T06:10:02+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "exception_id": "ex-1",
          "entrypoint": "task",
          "operation": "poll"
        },
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "exception_type": "TimeoutError",
          "message": "too early",
          "timestamp": "2026-12-04T05:00:00+00:00",
          "flow_id": "f-old",
          "hop_id": "h-old",
          "exception_id": "ex-old",
          "entrypoint": "task",
          "operation": "poll"
        },
        {
          "service_name": "editorial-manager",
          "instance_id": "ed-1",
          "exception_type": "ValueError",
          "message": "other group",
          "timestamp": "2026-12-04T06:20:00+00:00",
          "flow_id": "f-ed",
          "hop_id": "h-ed",
          "exception_id": "ex-ed",
          "entrypoint": "rpc",
          "operation": "generate"
        },
        {
          "service_name": "kontiki-observer",
          "instance_id": "ob-1",
          "exception_type": "RuntimeError",
          "message": "analysis",
          "timestamp": "2026-12-04T06:30:00+00:00",
          "flow_id": "f-ob",
          "hop_id": "h-ob",
          "exception_id": "ex-ob",
          "entrypoint": "rpc",
          "operation": "analyze"
        }
      ]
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
          "timestamp": "2026-12-04T05:00:00+00:00",
          "flow_id": "f-old",
          "hop_id": "h-old",
          "event_type": "earthquake.detected"
        }
      ]
      """
    Then the RPC response is
      """
      {
        "retained_from": "2026-12-04T05:00:00+00:00",
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00",
        "covered": true,
        "exceptions": [
          {
            "service_name": "earthquake-feed",
            "instance_id": "eq-1",
            "exception_type": "TimeoutError",
            "message": "feed down",
            "timestamp": "2026-12-04T06:10:02+00:00",
            "flow_id": "f-1",
            "hop_id": "h1",
            "exception_id": "ex-1",
            "entrypoint": "task",
            "operation": "poll"
          }
        ]
      }
      """

  Scenario: A flow is kept whole when one hop is in the group
    When I call the RPC flows on the service with the following arguments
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
          "eq-1": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "earthquake-feed",
              "instance_id": "eq-1",
              "group": "earth",
              "service_version": "1.4.0",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        },
        "editorial-manager": {
          "ed-1": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "editorial-manager",
              "instance_id": "ed-1",
              "group": "editorial",
              "service_version": "0.4.0",
              "kontiki_version": "2.7.0",
              "entrypoints": []
            }
          }
        }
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
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T05:00:00+00:00",
          "flow_id": "f-old",
          "hop_id": "h-old",
          "event_type": "earthquake.detected"
        },
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T06:10:00+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "event_type": "earthquake.detected"
        },
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T06:10:01+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "event_type": "registry.context.recorded",
          "context_id": "ctx-1",
          "context": {"decision": "queued"}
        },
        {
          "service_name": "editorial-manager",
          "instance_id": "ed-1",
          "timestamp": "2026-12-04T06:10:05+00:00",
          "flow_id": "f-1",
          "hop_id": "h2",
          "parent_hop_id": "h1",
          "event_type": "_rpc_event",
          "remote_method": "assess",
          "rpc_service": "editorial-manager"
        },
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T07:30:00+00:00",
          "flow_id": "f-1",
          "hop_id": "h3",
          "parent_hop_id": "h2",
          "event_type": "earthquake.detected"
        },
        {
          "service_name": "kontiki-ai",
          "instance_id": "ai-1",
          "timestamp": "2026-12-04T06:20:00+00:00",
          "flow_id": "f-ai",
          "hop_id": "h-ai",
          "event_type": "ai.run.requested"
        },
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T06:40:00+00:00",
          "flow_id": "f-census",
          "hop_id": "h-census",
          "event_type": "_rpc_event",
          "remote_method": "get_services",
          "rpc_service": "ServiceRegistry"
        }
      ]
      """
    Then the service calls the get_exceptions method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_exceptions
      """
      [
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "exception_type": "TimeoutError",
          "message": "feed down",
          "timestamp": "2026-12-04T06:10:02+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "exception_id": "ex-1",
          "entrypoint": "task",
          "operation": "poll"
        }
      ]
      """
    Then the RPC response is
      """
      {
        "retained_from": "2026-12-04T05:00:00+00:00",
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00",
        "covered": true,
        "flows": [
          {
            "flow_id": "f-1",
            "origin": "earthquake-feed",
            "types": ["earthquake.detected", "assess"],
            "hop_count": 2,
            "hop_delays_seconds": [5],
            "exception_ids": ["ex-1"],
            "context_ids": ["ctx-1"]
          },
          {
            "flow_id": "f-census",
            "origin": "earthquake-feed",
            "types": ["get_services"],
            "hop_count": 1,
            "hop_delays_seconds": [],
            "exception_ids": [],
            "context_ids": []
          }
        ]
      }
      """
    When I call the RPC flows on the service with the following arguments
      """
      {
        "scope": {"kind": "service", "name": "hazard-feed"},
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00"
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
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T05:00:00+00:00",
          "flow_id": "f-old",
          "hop_id": "h-old",
          "event_type": "earthquake.detected"
        },
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T06:10:00+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "event_type": "earthquake.detected"
        },
        {
          "service_name": "editorial-manager",
          "instance_id": "ed-1",
          "timestamp": "2026-12-04T06:10:05+00:00",
          "flow_id": "f-1",
          "hop_id": "h2",
          "parent_hop_id": "h1",
          "event_type": "_rpc_event",
          "remote_method": "assess"
        }
      ]
      """
    Then the service calls the get_exceptions method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_exceptions
      """
      []
      """
    Then the RPC response is
      """
      {
        "retained_from": "2026-12-04T05:00:00+00:00",
        "since": "2026-12-04T06:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00",
        "covered": true,
        "flows": []
      }
      """

  Scenario: One flow is a short tree and drops the context body
    When I call the RPC flow on the service with the following arguments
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
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T05:00:00+00:00",
          "flow_id": "f-old",
          "hop_id": "h-old",
          "event_type": "earthquake.detected"
        },
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T06:10:00+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "event_type": "earthquake.detected"
        },
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T06:10:01+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "event_type": "registry.context.recorded",
          "context_id": "ctx-1",
          "context": {"decision": "queued"}
        },
        {
          "service_name": "editorial-manager",
          "instance_id": "ed-1",
          "timestamp": "2026-12-04T06:10:05+00:00",
          "flow_id": "f-1",
          "hop_id": "h2",
          "parent_hop_id": "h1",
          "event_type": "_rpc_event",
          "remote_method": "assess"
        }
      ]
      """
    Then the service calls the get_exceptions method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_exceptions
      """
      [
        {
          "service_name": "earthquake-feed",
          "instance_id": "eq-1",
          "exception_type": "TimeoutError",
          "message": "feed down",
          "timestamp": "2026-12-04T06:10:02+00:00",
          "flow_id": "f-1",
          "hop_id": "h1",
          "exception_id": "ex-1",
          "entrypoint": "task",
          "operation": "poll"
        }
      ]
      """
    Then the RPC response is
      """
      {
        "flow_id": "f-1",
        "retained_from": "2026-12-04T05:00:00+00:00",
        "covered": true,
        "hops": [
          {
            "hop_id": "h1",
            "parent_hop_id": null,
            "service": "earthquake-feed",
            "at": "2026-12-04T06:10:00+00:00",
            "type": "earthquake.detected",
            "exceptions": [
              {
                "exception_id": "ex-1",
                "exception_type": "TimeoutError",
                "message": "feed down"
              }
            ],
            "context_ids": ["ctx-1"]
          },
          {
            "hop_id": "h2",
            "parent_hop_id": "h1",
            "service": "editorial-manager",
            "at": "2026-12-04T06:10:05+00:00",
            "type": "assess",
            "exceptions": [],
            "context_ids": []
          }
        ]
      }
      """

  Scenario: An unknown flow id is an empty tree
    When I call the RPC flow on the service with the following arguments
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
          "timestamp": "2026-12-04T05:00:00+00:00",
          "flow_id": "f-old",
          "hop_id": "h-old",
          "event_type": "earthquake.detected"
        }
      ]
      """
    Then the service calls the get_exceptions method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_exceptions
      """
      []
      """
    Then the RPC response is
      """
      {
        "flow_id": "missing",
        "retained_from": "2026-12-04T05:00:00+00:00",
        "covered": true,
        "hops": []
      }
      """

  Scenario: A null since starts at retained_from
    When I call the RPC flows on the service with the following arguments
      """
      {
        "scope": {"kind": "system"},
        "since": null,
        "until": "2026-12-04T07:00:00+00:00"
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
          "instance_id": "eq-1",
          "timestamp": "2026-12-04T05:00:00+00:00",
          "flow_id": "f-old",
          "hop_id": "h-old",
          "event_type": "earthquake.detected"
        }
      ]
      """
    Then the service calls the get_exceptions method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_exceptions
      """
      []
      """
    Then the RPC response is
      """
      {
        "retained_from": "2026-12-04T05:00:00+00:00",
        "since": "2026-12-04T05:00:00+00:00",
        "until": "2026-12-04T07:00:00+00:00",
        "covered": true,
        "flows": [
          {
            "flow_id": "f-old",
            "origin": "earthquake-feed",
            "types": ["earthquake.detected"],
            "hop_count": 1,
            "hop_delays_seconds": [],
            "exception_ids": [],
            "context_ids": []
          }
        ]
      }
      """

  Scenario: Failed queues return the count and not the body
    When I call the RPC failed_queues on the service with the following arguments
      """
      {
        "scope": {"kind": "group", "name": "earth"}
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
          "eq-1": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "earthquake-feed",
              "instance_id": "eq-1",
              "group": "earth",
              "service_version": "1.4.0",
              "kontiki_version": "2.7.0",
              "entrypoints": [
                {"type": "event", "name": "earthquake.detected", "mode": "competing"},
                {"type": "event", "name": "earthquake.broadcast", "mode": "broadcast"}
              ]
            }
          }
        },
        "editorial-manager": {
          "ed-1": {
            "status": "active",
            "last_heartbeat": "2026-12-04T06:59:00+00:00",
            "degraded_reason": null,
            "metadata": {
              "service_name": "editorial-manager",
              "instance_id": "ed-1",
              "group": "editorial",
              "service_version": "0.4.0",
              "kontiki_version": "2.7.0",
              "entrypoints": [
                {"type": "event", "name": "draft.ready", "mode": "competing"}
              ]
            }
          }
        }
      }
      """
    Then the service calls the list_failed_messages method on ServiceRegistry with the following parameters
      """
      {
        "service_name": "earthquake-feed",
        "name": "earthquake.detected",
        "limit": 1
      }
      """
    When ServiceRegistry returns the following result for list_failed_messages
      """
      {
        "count": 4,
        "messages": [{"secret": true}]
      }
      """
    Then the service calls the get_events method on ServiceRegistry with the following parameters
      """
      {}
      """
    When ServiceRegistry returns the following result for get_events
      """
      []
      """
    Then the RPC response is
      """
      {
        "retained_from": null,
        "covered": false,
        "queues": [
          {
            "service": "earthquake-feed",
            "event": "earthquake.detected",
            "count": 4
          }
        ]
      }
      """
    Then the service does not call the replay_failed_messages method on ServiceRegistry
    Then the service does not call the drop_failed_messages method on ServiceRegistry
