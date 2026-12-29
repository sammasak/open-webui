import importlib.util
import re

from fastapi import Depends
from open_webui.utils.managed_models import guard
from starlette.responses import JSONResponse

__all__ = ['guard', 'include']

NATIVE_PLAN_WRITES = re.compile(r'^/api/v1/notes/([^/]+)/(update|pages/update|delete|history/[^/]+/restore)$')


class PlanNotes:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and scope['method'] in ('POST', 'DELETE'):
            match = NATIVE_PLAN_WRITES.match(scope['path'])
            if match:
                from open_webui.utils.plans import is_plan

                if await is_plan(match.group(1)):
                    refusal = JSONResponse({'detail': 'plan_note_read_only'}, status_code=403)
                    await refusal(scope, receive, send)
                    return
        await self.app(scope, receive, send)


def include(app, router, **kwargs) -> None:
    app.include_router(router, dependencies=[Depends(guard)], **kwargs)
    if importlib.util.find_spec('planner_python') is not None:
        from open_webui.routers import plans

        app.include_router(plans.router, prefix='/api/v1/plans', tags=['plans'])
        app.add_middleware(PlanNotes)
