# ruff: noqa: F811
from __future__ import annotations

from fastapi.testclient import TestClient
from test_guides import approve, client  # noqa: F401
from test_reader_text import EDITION, reader_payload, import_guide, put_edition

from app.services.reader_text.edition import edition_lines


def test_private_two_line_pages_are_readable_editable_and_export_without_words(client: TestClient) -> None:
    edition = "\n".join(edition_lines(EDITION)[:5])
    data = reader_payload(edition)
    ids = [line['id'] for line in data['lines']]
    data['guide']['metadata'] = {'learningChunkPerSession': True, 'explicitGamePages': True}
    data['chunks'] = [{'id': 'passage', 'orderIndex': 0, 'lineIds': ids, 'label': 'The session passage'}]
    session = data['sessions'][0]
    session['chunkIds'] = ['passage']
    pages = session['pages'][:3]
    pages.append({'id': 'today', 'type': 'poem_chunk', 'title': 'Today’s lines',
                  'chunkIds': ['passage'], 'metadata': {'scope': 'today_chunks'}})
    expected = []
    count = (len(ids) + 1) // 2
    for kind in ['last_word_game', 'first_word_game', 'hidden_word_game', 'first_letter_game']:
        for index in range(count):
            page = {'id': f'{kind}_{index}', 'type': kind, 'title': f'Practice {index + 1}/{count}',
                    'chunkIds': ['passage'], 'metadata': {'lineIds': ids[index * 2:index * 2 + 2],
                    'splitGamePart': index + 1, 'splitGameParts': count}}
            pages.append(page)
            expected.append(page)
    pages.extend(session['pages'][4:])
    for index, page in enumerate(pages):
        page['orderIndex'] = index
    session['pages'] = pages
    guide_id = import_guide(client, data)
    assert put_edition(client, guide_id, edition).status_code == 200
    detail = client.get(f'/api/guides/{guide_id}').json()
    chunk = detail['poem']['chunks'][0]
    assert chunk['lineIds'] == ids
    assert chunk['lineNumbers'] == list(range(1, len(ids) + 1))
    assert chunk['text'].splitlines() == edition_lines(edition)
    assert client.get(f'/api/guides/{guide_id}/validate').json()['valid'] is True
    game = next(page for page in detail['sessions'][0]['pages'] if page['externalId'] == expected[0]['id'])
    invalid = {**game['metadata'], 'lineIds': ids[:3]}
    assert client.patch(f"/api/pages/{game['id']}", json={'metadata': invalid}).status_code == 200
    issues = client.get(f'/api/guides/{guide_id}/validate').json()['issues']
    assert any(issue['code'] == 'game_lines_count' for issue in issues)
    assert approve(client, f'/api/guides/{guide_id}/approve').status_code == 409
    assert client.patch(f"/api/pages/{game['id']}", json={'metadata': game['metadata']}).status_code == 200
    assert approve(client, f'/api/guides/{guide_id}/approve').status_code == 200
    result = client.get(f'/api/guides/{guide_id}/export')
    assert result.status_code == 200
    payload = result.json()
    exported = [page for page in payload['sessions'][0]['pages'] if page['type'].endswith('_game')]
    assert [(page['id'], page['metadata']) for page in exported] == [(page['id'], page['metadata']) for page in expected]
    assert 'text' not in payload['poem']
    assert all('text' not in line for line in payload['lines'])
    assert edition_lines(edition)[0] not in result.text
