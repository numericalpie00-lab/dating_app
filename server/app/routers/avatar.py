"""Deterministic SVG avatars so the demo works fully offline.

In production these would be user-uploaded photos on object storage behind a
CDN; the API would only store URLs (see ARCHITECTURE.md).
"""

import hashlib

from fastapi import APIRouter, Response

router = APIRouter(prefix="/api", tags=["avatar"])

PALETTES = [
    ("#FF655B", "#FD297B"),
    ("#7C4DFF", "#448AFF"),
    ("#00BFA5", "#64FFDA"),
    ("#FF9100", "#FFD740"),
    ("#EC407A", "#AB47BC"),
    ("#26A69A", "#66BB6A"),
    ("#5C6BC0", "#29B6F6"),
    ("#EF5350", "#FF7043"),
]


@router.get("/avatar/{seed}.svg")
async def avatar(seed: str):
    digest = hashlib.sha256(seed.encode()).digest()
    c1, c2 = PALETTES[digest[0] % len(PALETTES)]
    # Initial letter from the trailing name part of seeds like "42-Alice".
    name = seed.split("-", 1)[-1] or seed
    initial = name[0].upper() if name[:1].isalnum() else "?"
    tilt = (digest[1] % 60) - 30
    cx = 90 + digest[2] % 220
    cy = 120 + digest[3] % 260
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="400" height="520" viewBox="0 0 400 520">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1" gradientTransform="rotate({tilt} .5 .5)">
      <stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/>
    </linearGradient>
  </defs>
  <rect width="400" height="520" fill="url(#g)"/>
  <circle cx="{cx}" cy="{cy}" r="150" fill="#ffffff" opacity="0.10"/>
  <circle cx="{400 - cx}" cy="{520 - cy}" r="110" fill="#000000" opacity="0.07"/>
  <text x="200" y="295" font-family="system-ui, sans-serif" font-size="190"
        font-weight="700" fill="#ffffff" opacity="0.92" text-anchor="middle">{initial}</text>
</svg>"""
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )
