# kontiki-observer

Observation par IA d'un système distribué Kontiki. Il lance une mission, prête à `kontiki-ai` une consultation bornée du Registry, des logs et du journal, puis garde le prompt et la synthèse. Le produit lu dans l'onglet **AI Reports** est décrit dans [`activity-analysis.md`](../../docs/activity-analysis.md).

Nom de bus : **`kontiki-observer`**. Une réplique : le cron est dans le processus, SQLite est un fichier. Le service s'enregistre. Le TUI le reconnaît à ses RPC `list_reports` et `get_report`, pas à son nom.

Il ne parle pas au modèle. Il ne rejoue ni ne supprime de messages.

```text
cron (auto) | RPC analyze (manual)
        │  open_session(peer="ai")
        │  préambule + mission + cadre du run → ai.run.requested
        ▼
   kontiki-ai   (profil ops, in_session)
        │  RPC de lecture
        ▼
   kontiki-observer
        │  get_session() → ai.run.completed | ai.run.failed
        ▼
   kontiki-observer   prompt et synthèse enregistrés
   kontiki-tui   AI Reports, si le service est vivant
```

Le run est une session entre les deux instances. `kontiki-observer` appelle `open_session(peer="ai")` — le pair `ai` vaut `kontiki-ai` dans `kontiki.peers` — et publie `ai.run.requested` sur l'`EventSession` rendue. `kontiki-ai` le reçoit avec `@on_event(..., in_session=True)`. À la fin du run, `get_session().publish` renvoie `ai.run.completed` ou `ai.run.failed` à l'instance qui a ouvert, avec le même `session_id`. `kontiki-observer` les reçoit sur ses handlers `in_session`. Le `ref` est l'id du run : une instance peut en avoir plusieurs en vol.

La file `in_session` disparaît avec le processus. Si l'un des deux tombe pendant le run, le terminal est perdu. Le run reste `pending` jusqu'au délai, puis passe en `failed` (`EXPIRED`). La tâche `recover` fait cette clôture, y compris au démarrage, pour qu'un `auto` bloqué ne retienne pas le cron suivant.

Ces événements ne passent pas par la file compétitive de `ai.run.completed`. `editorial-manager` reste un autre client de `kontiki-ai`. Le profil `ops` est une entrée de la configuration de `kontiki-ai` : le modèle et l'allowlist. `default_profile` reste `editorial`. Le prompt n'y est pas.

## Configuration

Un cron. Deux fichiers, relus à chaque run, montés par le site sur le même modèle que les prompts d'`editorial-manager`. `ai.preamble` précède la mission. La mission du cron est `ai.prompt`. Celle d'un `analyze` est l'argument `instructions`. Il n'y a pas de catalogue de missions, pas de prompt par groupe, pas de groupe écrit dans le cron.

```yaml
app:
  sqlite_path: /var/lib/kontiki-observer/observer.sqlite
  cron: "0 7 * * *"
  ai:
    profile: ops
    preamble: /etc/kontiki-observer/prompts/preamble.md
    prompt: /etc/kontiki-observer/prompts/reading.md
  run_timeout_seconds: 900
  recover_interval_seconds: 60
  logs:
    directory: /var/log/kontiki
    max_lines: 200
```

`ai.profile` est le nom du profil `kontiki-ai` pour ces runs. `ai.preamble` et `ai.prompt` sont les fichiers montés sur l'observer. Les textes de référence sont `prompts/preamble.md` et `prompts/reading.md`, et leurs équivalents `prompts/preamble_fr.md` et `prompts/reading_fr.md`. Le préambule fixe le format Markdown, le fait que la synthèse répond à la mission, et qu'elle s'appuie sur les tools et l'input. La mission de référence décrit la lecture du mesh sur la période de l'input. Le budget d'enquête (`max_tool_calls`, `max_run_seconds`) est celui du profil. `run_timeout_seconds` reste au-dessus de ce `max_run_seconds`.

## Deux origines

`auto` et `manual` partagent le même traitement du résultat. L'origine fixe qui lance le run, d'où vient la mission, et quelles bornes l'input porte.

**`auto`.** Tâche cron. Périmètre `system`, sans fenêtre. `since` est la fin du dernier `auto` `ready`, `until` l'instant du cron. Le premier prend comme `since` l'événement le plus ancien du Registry. Un tracker vide laisse `since` vide. La mission est le fichier `ai.prompt`, relu à chaque run. Un seul `auto` `pending` à la fois.

**`manual`.** `analyze(scope, window, instructions)` répond tout de suite `{id}`. Le périmètre est `system`, un groupe ou un service. La fenêtre est `1h`, `6h`, `24h` ou `7d`. `instructions` est la mission de cet appel. Elle peut tourner pendant un `auto`.

Les deux ouvrent la session de la même façon. `ai.run.requested` porte `ai.profile`, le préambule puis la mission, `response_schema`, et un `input`. Le texte envoyé au modèle est le préambule, une ligne vide, puis la mission. Le `ref` est l'id du run.

L'input est le cadre du run : origine, périmètre, fenêtre s'il y en a une, `since`, `until`. Pour `auto`, `window` est absent. Les rapports précédents n'y sont pas. Les ouvrir est un appel de `list_reports` ou `get_report`, quand le prompt le demande.

## Lecture

Les RPC que le profil `ops` a le droit d'appeler. Ceux du Registry interrogent `ServiceRegistry` directement, puis coupent la réponse au périmètre et à la période. Le catalogue d'entrypoints et le corps des messages en échec ne sortent pas. `replay_failed_messages` et `drop_failed_messages` ne sont pas des tools.

| RPC | Rôle |
|---|---|
| `census` | Service, groupe, statut, `degraded_reason`, versions |
| `exceptions` | Index d'exceptions filtré |
| `flows` | Chaînes bornées : origine, types, hops, délais, exceptions et contextes rattachés |
| `flow` | L'arbre d'un flow. Argument : `_id` |
| `log` | Lignes de log d'un flow. Argument : `_id` |
| `logs` | Lignes de log d'un périmètre sur `[since, until)` |
| `failed_queues` | Compte par service et événement |
| `list_reports` | Index du journal |
| `get_report` | Prompt, synthèse, ou échec d'un run |

`flow` et `log` prennent `_id`. Le mot-clé `flow_id` est réservé par `Messenger.call` pour l'en-tête de traçage.

`census`, `exceptions`, `flows`, `flow` et `failed_queues` portent `retained_from`, les bornes demandées et `covered`. Le tracker du Registry est en mémoire : un redémarrage ou la rétention laisse un trou. `covered` faux signifie une absence de données. Une fenêtre couverte, sans flow, pour un service vivant au recensement, est une absence d'activité. Le run `auto` n'a pas de fenêtre au journal. `covered` s'applique à sa période, du `auto` précédent jusqu'à l'instant du cron.

`log` et `logs` lisent `app.logs.directory`. Le fichier d'une instance est `{service}-{id}.log` : `id` est l'instance id sans tirets, 12 caractères. Les backups numériques `{stem}.log.N` sont lus du plus grand N vers le fichier courant. `log` ouvre les instances qui ont un hop sur ce flow, et garde les lignes `[flow=<id>]` avec leur suite. `logs` ouvre les instances du périmètre et garde les enregistrements dans `[since, until)`. Les deux renvoient les `max_lines` dernières lignes et `truncated` quand le plafond en écarte. Pas de `retained_from`, pas de `covered`.

## Rapport

`response_schema` a un seul champ.

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["synthesis"],
  "properties": {
    "synthesis": {"type": "string", "minLength": 1}
  }
}
```

À `ai.run.completed` reçu dans la session, pour un `ref` encore `pending`, une `synthesis` chaîne non vide passe le run en `ready`. Un résultat sans ce champ, ou une chaîne vide, est `failed` avec `UNUSABLE_RESULT`. `ai.run.failed` enregistre le code et le message. La synthèse reste vide. `analyze` n'attend pas cette issue.

La ligne du journal garde la mission lue au lancement : le fichier `ai.prompt` pour `auto`, l'argument `instructions` pour `manual`. Le préambule reste la configuration du site. `since` de l'input n'est pas une colonne : le curseur du cron est `until_at` du dernier `auto` `ready`.

`list_reports` est l'index, le plus récent en premier : `id`, `at`, `origin`, `scope`, `window`, `status`.

`get_report` renvoie cette ligne plus `prompt`, `synthesis`, `code` et `message`.

## Modules

```text
kontiki_observer/
  service.py           cron auto, analyze, handlers in_session, expiration
  config.py
  models.py            Scope
  journal/
    delegate.py        session AI, complete/fail, RESPONSE_SCHEMA
    store.py           journal SQLite, table runs
  logs.py              fichiers d'instance, plafond de lignes
  registry/
    delegate.py        lectures bornées du ServiceRegistry et des logs
```

`service.py` lance, reçoit le terminal, et expose les RPC. Les lectures Registry et les logs passent par `RegistryDelegate`. La session et le journal passent par `JournalDelegate`. `journal` est construit avec le `registry`, pour résoudre `since` du premier `auto`.
