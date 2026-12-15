"""Esquemas de ``/api/musica`` (biblioteca de canciones de fondo)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class SongOut(BaseModel):
    id: str
    nombre: str
    formato: Literal["mp3", "m4a"]
    duracion_s: float
    bytes: int
    subida_en: str
    audio_url: str


class SongList(BaseModel):
    items: list[SongOut]
    max_bytes: int
    max_canciones: int
