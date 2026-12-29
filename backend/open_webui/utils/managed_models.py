import asyncio
import inspect
import json
import logging
import os
import sys
from contextvars import ContextVar
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from open_webui.models.access_grants import AccessGrants
from open_webui.models.model_history import ModelHistories
from open_webui.models.models import Models
from open_webui.utils.auth import get_verified_user

MARKER = 'managed_by'
OWNER = 'open-webui-declarative'
WHOLE = ('/sync', '/delete/all')
PREFIX = 'managed-models:'
REFUSED = 'Managed by the deployment configuration and read-only here: {}. Nothing was changed.'
RECONCILING: ContextVar[bool] = ContextVar('managed_models_reconciling', default=False)
log = logging.getLogger(__name__)
PROTECTED: list[tuple[object, str]] = []
TAKEN = PREFIX + ' not created by this configuration, set adopt to take over; nothing was changed: {}'


def declared() -> dict[str, dict]:
    path = os.environ.get('OPEN_WEBUI_MANAGED_MODELS')
    return json.loads(Path(path).read_text()) if path else {}


class ManagedModelError(HTTPException):
    def __init__(self, ids: set[str]):
        super().__init__(403, REFUSED.format(', '.join(sorted(ids))))


def protect(owner, name: str, ids_of, ids: frozenset[str], skip: bool = False) -> None:
    """Refuse a data-layer write that names a declared preset unless the reconciler makes it.

    `skip` writes are dropped with a warning instead: grant and on/off writes made by list-time code such as router
    model healing must not fail a model list; their HTTP routes are refused earlier by `guard`.
    """
    original = getattr(owner, name)
    signature = inspect.signature(original)

    async def wrapper(*args, **kwargs):
        hit = set() if RECONCILING.get() else ids & ids_of(signature.bind(*args, **kwargs).arguments)
        if not hit:
            return await original(*args, **kwargs)
        if not skip:
            raise ManagedModelError(hit)
        log.warning('%s skipped for declared model presets: %s', name, ', '.join(sorted(hit)))
        return await Models.get_model_by_id(*hit) if name == 'toggle_model_by_id' else []

    wrapper.__wrapped__ = original
    setattr(owner, name, wrapper)
    PROTECTED.append((owner, name))


def strings(*values) -> set[str]:
    return {v for v in values if isinstance(v, str)}


def model_grant(arguments: dict) -> set[str]:
    return strings(arguments['resource_id']) if arguments['resource_type'] == 'model' else set()


def install() -> None:
    if getattr(Models, 'managed_models_protected', False):
        return
    Models.managed_models_protected = True
    ids = frozenset(declared())
    protect(Models, '_write_model', lambda a: strings(a['form'].id, getattr(a.get('current'), 'id', None)), ids)
    protect(Models, '_delete_models', lambda a: strings(*a['ids']), ids)
    protect(Models, 'update_model_updated_at_by_id', lambda a: strings(a['id']), ids)
    protect(Models, 'toggle_model_by_id', lambda a: strings(a['id']), ids, skip=True)
    protect(ModelHistories, 'delete_history_entry', lambda a: strings(a['model_id']), ids)
    for name in ('replace_access_grants', 'grant_access', 'revoke_access', 'revoke_all_access', 'set_access_control'):
        protect(AccessGrants, name, model_grant, ids, skip=True)


def ids_in(items) -> set[str]:
    if not isinstance(items, list):
        return set()
    return {m['id'] for m in items if isinstance(m, dict) and isinstance(m.get('id'), str)}


async def router_ids(new) -> set[str]:
    """Router model IDs added or removed by a save; removing one deletes the model record of that ID."""
    from open_webui.models.config import Config

    return ids_in(new) ^ ids_in(await Config.get('router.models', []) or [])


async def guard(request: Request, user: Annotated[object, Depends(get_verified_user)]) -> None:
    """Refuse a write through the models or configs router that touches a declared preset, before the route runs."""
    if request.method in ('GET', 'HEAD', 'OPTIONS') or not (ids := set(declared())):
        return
    try:
        body = await request.json()
    except ValueError:
        body = None
    body = body if isinstance(body, dict) else {}
    path = request.url.path
    if path.endswith('/configs/router_models'):
        hit = ids & await router_ids(body.get('ROUTER_MODELS'))
    elif path.endswith('/configs/import'):
        config = body.get('config') if isinstance(body.get('config'), dict) else {}
        named = ids_in(config.get('evaluation.arena.models')) | ids_in(config.get('router.models'))
        hit = ids & (named | (await router_ids(config['router.models']) if 'router.models' in config else set()))
    elif '/configs/' in path:
        hit = set()
    elif path.endswith(WHOLE):
        hit = ids
    else:
        hit = ids & (ids_in([body, {'id': request.query_params.get('id')}]) | ids_in(body.get('models')))
    if hit:
        raise HTTPException(403, REFUSED.format(', '.join(sorted(hit))))


async def reconcile(spec: dict[str, dict], apply: bool) -> list[str]:
    """Bring the declared presets into the database through the model layer; return the planned steps."""
    from open_webui.models.access_grants import normalize_access_grants
    from open_webui.models.models import ModelForm

    def grants(items):
        return sorted((g['principal_type'], g['principal_id'], g['permission']) for g in normalize_access_grants(items))

    def state(m):
        meta = m.meta.model_dump()
        meta.pop('chat_variables_schema', None)
        return m.name, m.base_model_id, meta, m.params.model_dump(), m.is_active, grants(m.access_grants)

    forms = {
        id: ModelForm(
            id=id,
            name=item['name'],
            base_model_id=item.get('base_model_id'),
            params=item.get('params') or {},
            meta={**(item.get('meta') or {}), MARKER: OWNER},
            access_grants=item.get('access_grants') or [],
            is_active=item.get('is_active', True),
        )
        for id, item in spec.items()
    }
    current = {m.id: m for m in await Models.get_all_models()}
    ours = {id for id, m in current.items() if m.meta.model_dump().get(MARKER) == OWNER}
    taken = sorted(id for id in forms if id in current and id not in ours and not spec[id].get('adopt'))
    if taken:
        raise SystemExit(TAKEN.format(', '.join(taken)))
    steps = []
    for id, form in forms.items():
        m = current.get(id)
        if m is None:
            steps.append(('create', id, form, f'create {id} {form.name!r}'))
        elif state(form) != state(m):
            kind = 'adopt' if id not in ours else 'rename' if form.name != m.name else 'update'
            steps.append((kind, id, form, f'{kind} {id} {m.name!r} -> {form.name!r}'))
    steps += [('retire', id, None, f'retire {id}') for id in sorted(ours - forms.keys()) if current[id].is_active]
    RECONCILING.set(True)
    for kind, id, form, line in steps:
        print(PREFIX, line if apply else f'would {line}', flush=True)
        if not apply:
            continue
        if kind == 'create':
            done = await Models.insert_new_model(form, OWNER)
        elif kind == 'retire':
            done = await Models.toggle_model_by_id(id)
        else:
            done = await Models.update_model_by_id(id, form, user_id=OWNER)
            if done and grants(form.access_grants) != grants(current[id].access_grants):
                await AccessGrants.set_access_grants('model', id, form.access_grants)
        if not done:
            raise SystemExit(f'{PREFIX} {kind} {id} failed')
    if not steps:
        print(PREFIX, 'no changes', flush=True)
    return [line for *_, line in steps]


def main(argv: list[str]) -> None:
    if argv not in (['plan'], ['apply']):
        raise SystemExit('usage: python -m open_webui.utils.managed_models plan|apply')
    import open_webui.config  # noqa: F401
    from open_webui.internal.db import async_engine

    async def run():
        try:
            await reconcile(declared(), argv == ['apply'])
        finally:
            await async_engine.dispose()

    asyncio.run(run())


if __name__ == '__main__':
    from open_webui.utils.managed_models import main as canonical

    canonical(sys.argv[1:])
else:
    install()
