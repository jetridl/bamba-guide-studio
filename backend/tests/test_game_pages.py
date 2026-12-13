"""Line-level coverage guards for explicit game pages within one learning chunk."""
from __future__ import annotations

import copy
import unittest

from app.services.game_pages import game_page_errors


def plan() -> dict:
    ids = [f'line_{i}' for i in range(1, 6)]
    pages = [{'id': 'today', 'type': 'poem_chunk', 'chunkIds': ['passage'],
              'metadata': {'scope': 'today_chunks'}, 'orderIndex': 0}]
    for game in ['last_word_game', 'first_word_game', 'hidden_word_game', 'first_letter_game']:
        for i in range(3):
            pages.append({'id': f'{game}_{i}', 'type': game, 'orderIndex': len(pages),
                          'chunkIds': ['passage'], 'metadata': {'lineIds': ids[i * 2:i * 2 + 2],
                          'splitGamePart': i + 1, 'splitGameParts': 3}})
    return {'guide': {'metadata': {'explicitGamePages': True}},
            'chunks': [{'id': 'passage', 'lineIds': ids}], 'sessions': [{'chunkIds': ['passage'], 'pages': pages}]}


class GamePageTests(unittest.TestCase):
    def test_every_line_once_in_small_pages(self) -> None:
        self.assertEqual(game_page_errors(plan()), [])

    def test_wrong_line_count_reference_order_and_duplicates(self) -> None:
        for ids, code in [([], 'game_lines_count'), (['line_1', 'line_2', 'line_3'], 'game_lines_count'),
                          (['missing'], 'game_lines_reference'), (['line_1', 'line_1'], 'game_lines_reference'),
                          (['line_2', 'line_1'], 'game_lines_order'), (['line_1', 'line_3'], 'game_lines_order')]:
            with self.subTest(ids=ids):
                data = plan()
                data['sessions'][0]['pages'][1]['metadata']['lineIds'] = ids
                self.assertIn(code, {e['code'] for e in game_page_errors(data)})

    def test_omitted_or_repeated_part_blocks_the_round(self) -> None:
        for action in ['omit', 'repeat']:
            data = plan()
            pages = data['sessions'][0]['pages']
            if action == 'omit':
                pages.pop(3)
            else:
                pages.insert(3, copy.deepcopy(pages[2]))
            self.assertIn('game_round_coverage', {e['code'] for e in game_page_errors(data)})

    def test_missing_slice_or_wrong_part_number_is_not_silent(self) -> None:
        data = plan()
        data['sessions'][0]['pages'][1]['metadata'].pop('lineIds')
        self.assertIn('game_lines_missing', {e['code'] for e in game_page_errors(data)})
        data = plan()
        data['sessions'][0]['pages'][2]['metadata']['splitGamePart'] = 9
        self.assertIn('game_part_order', {e['code'] for e in game_page_errors(data)})

    def test_legacy_whole_chunk_pages_still_work(self) -> None:
        data = plan()
        data['guide']['metadata'] = {}
        for page in data['sessions'][0]['pages']:
            page['metadata'].pop('lineIds', None)
        self.assertEqual(game_page_errors(data), [])
