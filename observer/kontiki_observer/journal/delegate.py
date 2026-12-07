import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from kontiki.delegate import ServiceDelegate

from kontiki_observer.journal.store import Store
from kontiki_observer.models import Scope, scope_payload

WINDOWS = {"1h": 3600, "6h": 6 * 3600, "24h": 86400, "7d": 7 * 86400}

RESPONSE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["synthesis"],
    "properties": {
        "synthesis": {"type": "string", "minLength": 1},
    },
}


class JournalDelegate(ServiceDelegate):
    def __init__(self, messenger, registry):
        super().__init__()
        self._messenger = messenger
        self._registry = registry

    async def setup(self):
        self._app = self.container.settings.app
        self._store = Store(self._app.sqlite_path)
        logging.info("kontiki-observer ready")

    async def stop(self):
        self._store.close()

    async def open_run(self, origin, scope=None, window=None, instructions=None):
        if origin == "auto":
            if self._store.auto_pending():
                logging.warning("auto run already pending")
                return
            scope = Scope(kind="system")
            window = None
            since = self._store.latest_auto_until()
            if since is None:
                since = await self._registry.retained_from()
                logging.info("auto since from retained_from since=%s", since)
            until = _now()
        else:
            until_at = datetime.now(timezone.utc)
            since_at = until_at - timedelta(seconds=WINDOWS[window])
            since = since_at.isoformat()
            until = until_at.isoformat()
        mission = instructions if origin == "manual" else _text(self._app.ai.prompt)
        instructions = _join(_text(self._app.ai.preamble), mission)
        payload = _input(origin, scope, window, since, until)
        session = await self._messenger.open_session(peer="ai")
        run_id = str(uuid.uuid4())
        created_at = _now()
        self._store.create(run_id, origin, scope, window, until, mission, created_at)
        await self.add_context({"instructions": instructions, "input": payload})
        await session.publish(
            "ai.run.requested",
            {
                "ref": run_id,
                "profile": self._app.ai.profile,
                "instructions": instructions,
                "input": payload,
                "response_schema": RESPONSE_SCHEMA,
            },
        )
        logging.info("run started id=%s origin=%s", run_id, origin)
        return {"id": run_id}

    async def complete(self, payload):
        ref = payload["ref"]
        run = self._store.pending(ref)
        if run is None:
            logging.warning("run terminal ignored ref=%s", ref)
            return
        tokens = _token_total(payload)
        result = payload["result"]
        if not isinstance(result, dict) or "synthesis" not in result:
            self._store.fail(ref, "UNUSABLE_RESULT", "Synthesis is empty.", tokens)
            logging.warning("run unusable id=%s", ref)
            return
        synthesis = result["synthesis"]
        if not isinstance(synthesis, str) or synthesis == "":
            self._store.fail(ref, "UNUSABLE_RESULT", "Synthesis is empty.", tokens)
            logging.warning("run unusable id=%s", ref)
            return
        if not self._store.ready(ref, synthesis, tokens):
            return
        logging.info("run ready id=%s origin=%s tokens=%s", ref, run["origin"], tokens)

    async def fail(self, payload):
        ref = payload["ref"]
        tokens = _token_total(payload)
        if not self._store.fail(ref, payload["code"], payload["message"], tokens):
            logging.warning("run terminal ignored ref=%s", ref)
            return
        logging.info("run failed id=%s code=%s tokens=%s", ref, payload["code"], tokens)

    async def expire(self):
        count = self._store.expire(self._app.run_timeout_seconds)
        if count:
            logging.info("expired runs count=%s", count)

    def list_reports(self):
        return self._store.list_reports()

    def get_report(self, run_id):
        return self._store.get_report(run_id)


# -----
# Internal
# -----


def _now():
    return datetime.now(timezone.utc).isoformat()


def _token_total(payload):
    usage = payload.get("usage")
    if usage is None:
        return None
    total = usage["tokens"]["total"]
    if total is None:
        return None
    return total


def _join(preamble, mission):
    return preamble + "\n\n" + mission


def _text(path):
    text = Path(path).read_text()
    if text.endswith("\n"):
        text = text[:-1]
    return text


def _input(origin, scope, window, since, until):
    if origin == "auto":
        return {
            "origin": origin,
            "scope": scope_payload(scope.kind, scope.name),
            "since": since,
            "until": until,
        }
    return {
        "origin": origin,
        "scope": scope_payload(scope.kind, scope.name),
        "window": window,
        "since": since,
        "until": until,
    }
