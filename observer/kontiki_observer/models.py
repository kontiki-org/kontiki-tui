from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["system", "group", "service"]
    name: str | None = None

    @model_validator(mode="after")
    def check_name(self):
        if self.kind == "system":
            if self.name is not None:
                raise ValueError("system scope has no name")
        elif not self.name:
            raise ValueError("scope name is required")
        return self


def scope_payload(kind, name):
    if kind == "system":
        return {"kind": "system"}
    return {"kind": kind, "name": name}
