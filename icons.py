"""Ícones próprios, enviados como emojis do aplicativo."""
import logging
from pathlib import Path

_cache = {}

async def load(client):
    try:
        have = {e.name: e for e in await client.fetch_application_emojis()}
        for f in sorted(Path(__file__).with_name("icons").glob("*.png")):
            e = have.get(f.stem) or await client.create_application_emoji(name=f.stem, image=f.read_bytes())
            _cache[f.stem[3:]] = str(e)
    except Exception:
        logging.getLogger("sejavip").exception("ícones indisponíveis, seguindo sem eles")

def ico(name, fallback=None):
    return _cache.get(name, fallback)
