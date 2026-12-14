# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： mark_chunk_handle.py
    @date：2024/7/23 16:52
    @desc:
"""
import re
from typing import List

from common.chunk.i_chunk_handle import IChunkHandle


# A separator is a boundary, not another character outside the user's budget.
_SENTENCE_END = re.compile(r"[。！？；\n]|[.!?;](?=\s|$)")
_SPACE = re.compile(r"\s")
# Keep a link, image reference or a Markdown table row whole when it fits.
_ATOM = re.compile(r"(?m)^[ \t]*\|[^\r\n]*\|[ \t]*$|!?\[[^\]\n]*\]\([^\s)]+\)|https?://[^\s<>，。；！？]+")


def _chunks(text: str, size: int):
    start = 0
    atoms = _ATOM.finditer(text)
    atom = next(atoms, None)
    while start < len(text):
        end = min(start + size, len(text))
        cut = end
        if end < len(text):
            # Prefer a sentence or row boundary; fall back to a word, then a
            # hard limit. Advance once in source order, including long tokens.
            for pattern in (() if text[end].isspace() else (_SENTENCE_END, _SPACE)):
                last = None
                for match in pattern.finditer(text, start, end):
                    last = match.end()
                if last is not None:
                    cut = last
                    break
            while atom is not None and atom.end() <= cut:
                atom = next(atoms, None)
            if atom is not None and atom.start() < cut < atom.end() and atom.end() - atom.start() <= size:
                cut = atom.end() if atom.end() <= end else atom.start()
        part = text[start:cut].strip()
        if part:
            yield part
        start = cut


class MarkChunkHandle(IChunkHandle):
    def handle(self, chunk_list: List[str], chunk_size: int = 256):
        if not isinstance(chunk_size, int) or chunk_size <= 0:
            raise ValueError("chunk_size must be a positive integer")
        return [part for text in chunk_list for part in _chunks(text, chunk_size)]
