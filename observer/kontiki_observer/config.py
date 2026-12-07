# Observer configuration: journal, cron, AI run material, and deadlines.
#
# Example (all fields):
#
# app:
#   sqlite_path: /var/lib/kontiki-observer/observer.sqlite
#   cron: "0 7 * * *"
#   ai:
#     profile: ops
#     preamble: /etc/kontiki-observer/prompts/preamble.md
#     prompt: /etc/kontiki-observer/prompts/reading.md
#   run_timeout_seconds: 900
#   recover_interval_seconds: 60
#   logs:
#     directory: /var/log/kontiki
#     max_lines: 200
from pydantic import BaseModel, ConfigDict, Field


class AiConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    profile: str = Field(min_length=1)
    preamble: str = Field(min_length=1)
    prompt: str = Field(min_length=1)


class LogsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    directory: str = Field(min_length=1)
    max_lines: int = Field(gt=0)


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    sqlite_path: str = Field(min_length=1)
    cron: str = Field(min_length=1)
    ai: AiConfig
    run_timeout_seconds: int = Field(gt=0)
    recover_interval_seconds: int = Field(gt=0)
    logs: LogsConfig


class ServiceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    app: AppConfig
