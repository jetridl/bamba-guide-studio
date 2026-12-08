from __future__ import annotations

from collections.abc import Mapping
from typing import Any

GAME_PAGE_ROUND_TYPES = {
    "first_word_game": "firstWord",
    "first_letter_game": "firstLetter",
    "full_chunk_typing_game": "fullChunkTyping",
    "last_word_game": "lastWord",
    "first_last_word_game": "firstAndLast",
    "hidden_word_game": "hiddenWord",
}


def derive_round_type(page_type: str) -> str | None:
    return GAME_PAGE_ROUND_TYPES.get(page_type)


CHUNK_SCOPED_PAGE_TYPES = set(GAME_PAGE_ROUND_TYPES) | {"poem_chunk"}


def is_whole_poem_page(page_type: str, metadata: Mapping[str, Any] | None) -> bool:
    """The app's whole-poem reading page: a poem_chunk page showing the poem itself.

    It carries no chunks of its own and inherits none, because its body is the
    poem. Export, version history and validation all read this one rule, so the
    Studio never judges a page by chunks the export will not write.
    """
    return page_type == "poem_chunk" and (metadata or {}).get("scope") == "whole_poem"

# Studio can author these page types, but the Bamba app parser cannot render them yet.
# `fullChunkTyping` makes the app reject the whole guide; the other two show an empty page.
# Export stays blocked until the app supports them.
APP_UNSUPPORTED_PAGE_TYPES = {"recap_previous", "whole_poem", "full_chunk_typing_game"}
