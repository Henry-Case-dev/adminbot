#!/usr/bin/env python3
"""Reviewer-selected novel valid combination for updated AGENTS check:
render_chart (new tool) -> linked_chat transfer_media (new tool) to a
different chat through an explicit directional link. No code/prompt changes
for this combination; real ToolRouter/chat_links/media_artifacts route.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-COMBINED-INTEGRATE-2-58--1ba1ec8cd8bd-555026be')
sys.path.insert(0, str(ROOT))

from services import chat_links
from services import media_artifacts as ma
from services.database import DatabaseService
from services.tool_router import ToolContext, ToolDeps, ToolRouter


class ProbeBot:
    id = 42

    def __init__(self):
        self.sent_photos = []

    async def get_chat_member(self, chat_id, user_id):
        if int(user_id) in (9, self.id):
            return SimpleNamespace(status='administrator')
        return SimpleNamespace(status='member')

    async def send_photo(self, chat_id, file, **kwargs):
        raw = getattr(file, 'data', None)
        if raw is None:
            path = getattr(file, 'path', None)
            raw = Path(path).read_bytes() if path else b''
        self.sent_photos.append({
            'chat_id': int(chat_id),
            'kwargs': dict(kwargs),
            'sha': hashlib.sha256(bytes(raw)).hexdigest(),
        })
        return SimpleNamespace(message_id=777)


async def main():
    with tempfile.TemporaryDirectory() as td:
        old = os.environ.get('IMAGE_ARTIFACT_DIR')
        os.environ['IMAGE_ARTIFACT_DIR'] = str(Path(td) / 'artifacts')
        try:
            db = DatabaseService(str(Path(td) / 'novel.sqlite'))
            await db.initialize()
            try:
                await chat_links.ensure_schema(db)
                bot = ProbeBot()
                link, reason = await chat_links.create_link(
                    db, actor_user_id=9, source_chat_id=-100951,
                    target_chat_id=-100952,
                    permissions={'transfer': True},
                    topics=[5], initiators=[7], data_classes=['media'],
                    bot=bot, now=1700000000)
                router = ToolRouter(ToolDeps(None, None, db=db))
                ctx = ToolContext(-100951, 'построй график и передай в связанный чат',
                                  bot=bot, user_id=7,
                                  correlation_id='novel-combo-probe')
                spec = {
                    'chart_type': 'line', 'title': 'Novel combo',
                    'unit': 'ед',
                    'series': [{'label': 'S1', 'points': [
                        {'x': 'A', 'y': 3.25}, {'x': 'B', 'y': 7.75}]}],
                }
                chart = json.loads(await router.dispatch(
                    'render_chart', spec, ctx))
                asset_id = str((chart.get('artifact') or {}).get('asset_id') or '')
                artifact = ma.load_artifact(asset_id, chat_id=-100951)
                disk_sha = (hashlib.sha256(artifact.path.read_bytes()).hexdigest()
                            if artifact is not None else '')
                transfer = json.loads(await router.dispatch(
                    'linked_chat', {
                        'operation': 'transfer_media',
                        'target_chat_id': -100952,
                        'topic_id': 5,
                        'asset_id': asset_id,
                    }, ctx))
                photo = bot.sent_photos[0] if bot.sent_photos else {}
                # Reverse direction must still be denied (explicit direction).
                reverse = json.loads(await router.dispatch(
                    'linked_chat', {
                        'operation': 'transfer_media',
                        'target_chat_id': -100951,
                        'asset_id': asset_id,
                    }, ToolContext(-100952, 'reverse', bot=bot, user_id=7)))
                print(json.dumps({
                    'link_created': bool(link), 'link_reason': reason,
                    'chart_status': chart.get('status'),
                    'chart_asset_id': asset_id,
                    'disk_png_sha': disk_sha,
                    'transfer': transfer,
                    'delivered_photo': photo,
                    'delivered_sha_matches_disk': bool(
                        disk_sha and photo.get('sha') == disk_sha),
                    'delivered_chat': photo.get('chat_id'),
                    'delivered_thread': (photo.get('kwargs') or {}).get(
                        'message_thread_id'),
                    'reverse_reason': reverse.get('reason'),
                    'reverse_status': reverse.get('status'),
                }, ensure_ascii=False, indent=2, default=str))
            finally:
                await db.close()
        finally:
            if old is None:
                os.environ.pop('IMAGE_ARTIFACT_DIR', None)
            else:
                os.environ['IMAGE_ARTIFACT_DIR'] = old


if __name__ == '__main__':
    asyncio.run(main())
