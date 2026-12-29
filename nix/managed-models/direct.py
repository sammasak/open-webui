import asyncio
import json
import sys


async def outcome(call):
    from open_webui.utils.managed_models import ManagedModelError

    try:
        result = await call()
    except ManagedModelError as e:
        return f"refused: {e.detail}"
    except Exception as e:
        return f"error: {type(e).__name__}: {e}"
    return f"returned: {type(result).__name__}"


async def layer(id, history_id):
    from open_webui.models.access_grants import AccessGrants
    from open_webui.models.model_history import ModelHistories
    from open_webui.models.models import ModelForm, Models

    form = ModelForm(**{**(await Models.get_model_by_id(id)).model_dump(), "name": "Synthetic Data Layer Edit"})
    calls = {
        "update_model_by_id": lambda: Models.update_model_by_id(id, form),
        "insert_new_model": lambda: Models.insert_new_model(form, "synthetic-user"),
        "toggle_model_by_id": lambda: Models.toggle_model_by_id(id),
        "update_model_updated_at_by_id": lambda: Models.update_model_updated_at_by_id(id),
        "delete_model_by_id": lambda: Models.delete_model_by_id(id),
        "delete_all_models": lambda: Models.delete_all_models(),
        "sync_models": lambda: Models.sync_models("synthetic-user", []),
        "delete_history_entry": lambda: ModelHistories.delete_history_entry(id, history_id),
        "set_access_grants": lambda: AccessGrants.set_access_grants("model", id, []),
        "grant_access": lambda: AccessGrants.grant_access("model", id, "user", "synthetic-user", "write"),
        "revoke_access": lambda: AccessGrants.revoke_access("model", id, "anyone", "*", "read"),
        "revoke_all_access": lambda: AccessGrants.revoke_all_access("model", id),
        "set_access_control": lambda: AccessGrants.set_access_control("model", id, None),
    }
    return {name: await outcome(call) for name, call in calls.items()}


async def tool(id, admin_id):
    from open_webui.main import app
    from open_webui.models.users import Users
    from open_webui.tools.builtin import manage_model
    from starlette.requests import Request

    user = (await Users.get_user_by_id(admin_id)).model_dump()
    request = Request({"type": "http", "app": app, "method": "POST", "path": "/", "headers": [], "query_string": b""})
    context = {"__request__": request, "__user__": user, "__metadata__": {}}
    view = json.loads(await manage_model("view", id=id, **context))
    edit = {"name": "Synthetic Chat Edit", "system": "Synthetic chat change."}
    update = json.loads(await manage_model("update", id=id, model=edit, **context))
    return {"view": view, "update": update}


async def heal(id):
    from open_webui.models.config import Config
    from open_webui.utils.router_models import LEGACY_CONFIG_KEYS, heal_router_models

    arena = [{"id": id, "name": "Synthetic Arena", "meta": {"model_ids": ["synthetic-base"], "access_grants": []}}]
    await Config.upsert({"evaluation.arena.enable": False, "evaluation.arena.models": arena}, skip_managed=True)
    config = await Config.get_many(*LEGACY_CONFIG_KEYS, "router.models")
    healed = await heal_router_models([{"id": "synthetic-base"}], config)
    return {"router_ids": sorted(m["id"] for m in healed)}


async def run(mode, args):
    import open_webui.config  # noqa: F401
    import open_webui.utils.managed_models  # noqa: F401
    from open_webui.internal.db import async_engine

    try:
        return await {"layer": layer, "tool": tool, "heal": heal}[mode](*args)
    finally:
        await async_engine.dispose()


print("direct:", json.dumps(asyncio.run(run(sys.argv[1], sys.argv[2:]))))
