"""Validate authored game-page slices without needing the poem's words.

Shared verbatim by bamba-content/tools and Studio's validation service.
"""
from __future__ import annotations

from typing import Any

GAMES = {'last_word_game', 'first_word_game', 'first_last_word_game',
         'hidden_word_game', 'first_letter_game'}


def game_page_errors(plan: dict[str, Any]) -> list[dict[str, str]]:
    chunks = {chunk['id']: chunk['lineIds'] for chunk in plan.get('chunks', [])}
    strict = plan.get('guide', {}).get('metadata', {}).get('explicitGamePages') is True
    errors: list[dict[str, str]] = []

    def fail(code: str, target: str, message: str) -> None:
        errors.append({'code': code, 'target': target, 'message': message})

    def selected(page: dict[str, Any], session: dict[str, Any]) -> list[str]:
        full = [lid for cid in (page.get('chunkIds') or session.get('chunkIds', []))
                for lid in chunks.get(cid, [])]
        metadata = page.get('metadata') or {}
        if 'lineIds' not in metadata:
            if strict and page['type'] in GAMES:
                fail('game_lines_missing', page['id'], 'Choose one or two lines for this game page.')
            return full
        ids = metadata['lineIds']
        if page['type'] not in GAMES:
            fail('game_lines_type', page['id'], 'Line selections are only supported on game pages.')
        if not isinstance(ids, list) or not 1 <= len(ids) <= 2 or any(not isinstance(lid, str) for lid in ids):
            fail('game_lines_count', page['id'], 'A game page must select one or two lines.')
            return []
        if len(set(ids)) != len(ids) or any(lid not in full for lid in ids):
            fail('game_lines_reference', page['id'], 'Select distinct lines from the linked learning chunk.')
            return []
        start = full.index(ids[0])
        if ids != full[start:start + len(ids)]:
            fail('game_lines_order', page['id'], 'Select consecutive lines in poem order.')
        return ids

    for session in plan.get('sessions', []):
        pages = sorted(session['pages'], key=lambda page: page['orderIndex'])
        today = [lid for page in pages
                 if page['type'] == 'poem_chunk' and (page.get('metadata') or {}).get('scope') == 'today_chunks'
                 for cid in page.get('chunkIds', []) for lid in chunks.get(cid, [])]
        blocks: list[list[dict[str, Any]]] = []
        previous: str | None = None
        for page in pages:
            kind = page['type']
            metadata = page.get('metadata') or {}
            if 'lineIds' in metadata or (strict and kind in GAMES):
                selected(page, session)
            if kind not in GAMES or metadata.get('recapOffsetDays'):
                previous = None
                continue
            if previous != kind or metadata.get('splitGamePart') == 1:
                blocks.append([])
            blocks[-1].append(page)
            previous = kind
        for block in blocks:
            explicit = any('lineIds' in (page.get('metadata') or {}) for page in block)
            if not strict and not explicit:
                continue
            actual = [lid for page in block for lid in selected(page, session)]
            if actual != today:
                fail('game_round_coverage', block[0]['id'], 'This round must cover every new line once, in passage order.')
            if strict:
                total = len(block)
                for index, page in enumerate(block, start=1):
                    metadata = page.get('metadata') or {}
                    if metadata.get('splitGamePart') != index or metadata.get('splitGameParts') != total:
                        fail('game_part_order', page['id'], 'Number game pages in order within their complete round.')
    # A malformed page is visited during both page and round checks.
    return [dict(item) for item in {tuple(error.items()): error for error in errors}.values()]
