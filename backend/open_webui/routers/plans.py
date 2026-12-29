from fastapi import APIRouter, Depends, HTTPException
from open_webui.internal.db import get_async_session
from open_webui.utils import plans
from open_webui.utils.auth import get_verified_user
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


class Form(BaseModel):
    model_config = ConfigDict(extra='forbid')


class CreateForm(Form):
    title: str = Field(min_length=1)
    zone: str
    places: list[dict] = []
    visits: list[dict] = []
    mentions: list[dict] = []
    folder_id: str | None = None
    origin_chat_id: str | None = None


class RenameForm(Form):
    title: str = Field(min_length=1)


class CommandForm(Form):
    id: str = Field(min_length=1, max_length=128)
    command: dict


async def run(call):
    try:
        return await call
    except plans.PlanError as error:
        raise HTTPException(status_code=error.status, detail=error.code) from None


@router.post('/create')
async def create_plan(form: CreateForm, user=Depends(get_verified_user), db: AsyncSession = Depends(get_async_session)):
    document = form.model_dump(include={'zone', 'places', 'visits', 'mentions'})
    meta = {'origin_chat_id': form.origin_chat_id} if form.origin_chat_id else {}
    return await run(plans.create(user.id, form.title, document, folder_id=form.folder_id, meta=meta, db=db))


@router.get('/')
async def list_plans(user=Depends(get_verified_user), db: AsyncSession = Depends(get_async_session)):
    return await run(plans.listing(user.id, db))


@router.get('/{id}')
async def get_plan(id: str, user=Depends(get_verified_user), db: AsyncSession = Depends(get_async_session)):
    async def read():
        return plans.view(await plans.load(id, user.id, 'read', db))

    return await run(read())


@router.post('/{id}/rename')
async def rename_plan(
    id: str, form: RenameForm, user=Depends(get_verified_user), db: AsyncSession = Depends(get_async_session)
):
    return await run(plans.rename(id, user.id, form.title, db))


@router.post('/{id}/commands')
async def apply_command(
    id: str, form: CommandForm, user=Depends(get_verified_user), db: AsyncSession = Depends(get_async_session)
):
    return await run(plans.apply(id, user.id, form.id, form.command, db))


@router.delete('/{id}')
async def delete_plan(id: str, user=Depends(get_verified_user), db: AsyncSession = Depends(get_async_session)):
    return await run(plans.remove(id, user.id, db))
