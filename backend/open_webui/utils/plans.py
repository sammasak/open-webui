import argparse
import asyncio
import hashlib
import json
import sys
import time
import uuid
from pathlib import Path

import planner_python
from open_webui.internal.db import get_async_db_context
from open_webui.models.chats import Chats
from open_webui.models.notes import Note, Notes, normalize_pages
from open_webui.utils.access_control.folders import has_folder_write_access
from open_webui.utils.access_control.notes import has_note_access
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

RECEIPTS = 64
ATTEMPTS = 8
VIEWER = {'busy': [], 'fresh': True}
LEGACY = 'open-webui-maps-trips'


class PlanError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def engine(request: dict) -> dict:
    reply = json.loads(planner_python.call(json.dumps({'protocol': 1, **request})))
    if not reply['ok']:
        code = reply['error']['code']
        raise PlanError(409 if code == 'stale_revision' else 422, code)
    return reply


def digest(command: dict) -> str:
    return hashlib.sha256(json.dumps(command, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def view(note) -> dict:
    data = note.data or {}
    return {
        'id': note.id,
        'title': note.title,
        'owner': note.user_id,
        'folder_id': note.folder_id,
        'plan': engine({'op': 'validate', 'plan': data.get('plan')})['plan'],
        'origin_chat_id': (note.meta or {}).get('planning', {}).get('origin_chat_id'),
        'updated_at': note.updated_at,
    }


async def create(
    user_id: str,
    title: str,
    document: dict,
    folder_id: str | None = None,
    meta: dict | None = None,
    db: AsyncSession | None = None,
) -> dict:
    async with get_async_db_context(db) as db:
        if folder_id is not None and not await has_folder_write_access(user_id, folder_id, db=db):
            raise PlanError(403, 'folder_not_writable')
        chat = (meta or {}).get('origin_chat_id')
        if chat is not None and await Chats.get_chat_by_id_and_user_id(chat, user_id, db=db) is None:
            raise PlanError(422, 'unknown_chat')
        id = str(uuid.uuid4())
        plan = engine({'op': 'validate', 'plan': {**document, 'id': id, 'rev': '0'}})['plan']
        now = time.time_ns()
        note = Note(
            id=id,
            user_id=user_id,
            title=title,
            data={**normalize_pages({}, title), 'plan': plan, 'plan_receipts': {}},
            meta={'planning': meta or {}},
            folder_id=folder_id,
            created_at=now,
            updated_at=now,
        )
        db.add(note)
        await db.commit()
        return view(note)


async def load(id: str, user_id: str, permission: str, db: AsyncSession):
    note = await Notes.get_note_by_id(id, db=db)
    if note is None or 'plan' not in (note.data or {}):
        raise PlanError(404, 'not_found')
    if not await has_note_access(user_id, note, 'read', db):
        raise PlanError(404, 'not_found')
    if permission == 'owner' and note.user_id != user_id:
        raise PlanError(403, 'owner_only')
    if permission == 'write' and not await has_note_access(user_id, note, 'write', db):
        raise PlanError(403, 'read_only')
    return note


async def listing(user_id: str, db: AsyncSession) -> list[dict]:
    notes = await Notes.get_notes_by_user_id(user_id, 'read', skip=None, limit=None, db=db)
    plans = []
    for note in notes:
        if 'plan' in (note.data or {}):
            try:
                plans.append(view(note))
            except PlanError:
                continue
    return plans


async def write(id: str, seen: int, db: AsyncSession, **values) -> bool:
    result = await db.execute(
        update(Note).where(Note.id == id, Note.updated_at == seen).values(updated_at=time.time_ns(), **values)
    )
    await db.commit()
    return result.rowcount == 1


async def rename(id: str, user_id: str, title: str, db: AsyncSession) -> dict:
    for _ in range(ATTEMPTS):
        note = await load(id, user_id, 'write', db)
        if await write(id, note.updated_at, db, title=title, data=normalize_pages(note.data, title)):
            return view(await load(id, user_id, 'read', db))
    raise PlanError(409, 'busy')


async def apply(id: str, user_id: str, command_id: str, command: dict, db: AsyncSession) -> dict:
    hashed = digest(command)
    for _ in range(ATTEMPTS):
        note = await load(id, user_id, 'write', db)
        data = note.data
        receipts = dict(data.get('plan_receipts') or {})
        if command_id in receipts:
            if receipts[command_id]['sha256'] != hashed:
                raise PlanError(409, 'command_conflict')
            return {**view(note), 'command': command_id, 'rev': receipts[command_id]['rev'], 'replayed': True}
        plan = engine({'op': 'validate', 'plan': data.get('plan')})['plan']
        reply = engine({'op': 'review', 'plan': plan, 'command': command, 'viewer': VIEWER})
        rev = str(int(plan['rev']) + 1)
        candidate = {**reply['shared']['candidate'], 'rev': rev}
        receipts[command_id] = {'sha256': hashed, 'rev': rev}
        receipts = dict(list(receipts.items())[-RECEIPTS:])
        if await write(id, note.updated_at, db, data={**data, 'plan': candidate, 'plan_receipts': receipts}):
            return {**view(await load(id, user_id, 'read', db)), 'command': command_id, 'rev': rev, 'replayed': False}
    raise PlanError(409, 'busy')


async def remove(id: str, user_id: str, db: AsyncSession) -> bool:
    await load(id, user_id, 'owner', db)
    return await Notes.delete_note_by_id(id, db=db)


def legacy_plan(export: dict, key: str, zone: str) -> tuple[str, dict, dict]:
    if export.get('format') != LEGACY or export.get('version') != 1:
        raise PlanError(422, 'unsupported_export')
    trip = next((t for t in export.get('trips', []) if t.get('key') == key), None)
    if trip is None:
        raise PlanError(404, 'unknown_trip')
    body = json.loads(trip['body'])
    stops = [s for s in body.get('stops', []) if 'lat' in s and 'lon' in s]
    places = [
        {
            'id': f's{n}',
            'label': str(s.get('name') or f'Stop {n}'),
            'lat_e6': round(float(s['lat']) * 1_000_000),
            'lon_e6': round(float(s['lon']) * 1_000_000),
        }
        for n, s in enumerate(stops, 1)
    ]
    document = {'zone': zone, 'places': places, 'visits': [], 'mentions': []}
    legacy = {'key': key, 'sha256': hashlib.sha256(trip['body'].encode()).hexdigest()}
    return str(body.get('name') or key), document, {'legacy': legacy}


async def import_legacy(path: Path, key: str, owner: str, folder: str, zone: str) -> dict:
    from open_webui.models.users import Users

    if await Users.get_user_by_id(owner) is None:
        raise PlanError(404, 'unknown_owner')
    title, document, meta = legacy_plan(json.loads(path.read_text()), key, zone)
    return await create(owner, title, document, folder_id=folder, meta=meta)


async def is_plan(id: str) -> bool:
    note = await Notes.get_note_by_id(id)
    return note is not None and 'plan' in (note.data or {})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python -m open_webui.utils.plans')
    commands = parser.add_subparsers(dest='action', required=True)
    imported = commands.add_parser('import')
    imported.add_argument('export', type=Path)
    imported.add_argument('--trip', required=True)
    imported.add_argument('--owner', required=True)
    imported.add_argument('--folder', required=True)
    imported.add_argument('--zone', required=True)
    args = parser.parse_args(argv)
    try:
        plan = asyncio.run(import_legacy(args.export, args.trip, args.owner, args.folder, args.zone))
    except PlanError as error:
        print(f'plans: {error.code}', file=sys.stderr)
        return 1
    print(f'plans: imported {plan["id"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
