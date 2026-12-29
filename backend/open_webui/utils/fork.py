import importlib.util

from fastapi import Depends
from open_webui.utils.managed_models import guard

__all__ = ['guard', 'include']


def include(app, router, **kwargs) -> None:
    app.include_router(router, dependencies=[Depends(guard)], **kwargs)
    if importlib.util.find_spec('planner_python') is not None:
        from open_webui.routers import plans

        app.include_router(plans.router, prefix='/api/v1/plans', tags=['plans'])
