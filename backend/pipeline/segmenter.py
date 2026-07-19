"""长文本分段：按句子边界切分，避免打断语义；并记录每段的时间戳范围。

设计要点：
  - 不简单地按固定长度硬切，而是在句号/问号/感叹号/换行处断开；
  - 支持段间重叠（OVERLAP），让相邻段保留少量上下文；
  - 若提供原始字幕 segments（带 start/end），可为每段推算时间范围，供「时间线」使用。
"""
from dataclasses import dataclass
from typing import List, Optional

import re

# 句子结束标点（中英文），用于断句
_SENT_SPLIT = re.compile(r"(?<=[。！？!?；;\n])")

# 清理多余空白
_CLEAN = re.compile(r"\s+")

# 单段最小字符数（低于此不单独成段，继续累积）
_MIN_CHUNK = 200


@dataclass
class Chunk:
    text: str
    start: float = 0.0  # 该段在视频中的起始秒数
    end: float = 0.0    # 结束秒数


def _build_time_map(segments) -> tuple:
    """根据原始字幕片段，建立「字符位置 -> 时间」映射。"""
    mapping = []
    pos = 0
    for seg in segments or []:
        mapping.append((pos, float(seg.start)))
        pos += len(seg.text) + 1  # +1 模拟拼接时的分隔符
    return mapping, pos


def _time_at(pos: int, mapping: list) -> float:
    t = 0.0
    for char_pos, tm in mapping:
        if char_pos <= pos:
            t = tm
        else:
            break
    return t


def segment_text(
    text: str,
    segments: Optional[list] = None,
    max_chars: int = 1500,
    overlap: int = 0,
) -> List[Chunk]:
    """将长文本切分为若干 Chunk。"""
    if not text or not text.strip():
        return []

    mapping, total = _build_time_map(segments)
    sentences = [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()]
    # 极长单句（无标点）需二次硬切，防止超过 max_chars 太多
    sentences = _hard_split_long(sentences, max_chars)

    chunks: List[Chunk] = []
    buf: List[str] = []
    buf_len = 0
    char_cursor = 0  # 当前已消费字符位置（用于时间映射）

    def flush():
        nonlocal buf, buf_len, char_cursor
        if not buf:
            return
        chunk_text = " ".join(buf)
        start_pos = char_cursor - buf_len
        c = Chunk(
            text=chunk_text,
            start=_time_at(max(0, start_pos), mapping),
            end=_time_at(char_cursor, mapping),
        )
        chunks.append(c)
        buf = []
        buf_len = 0

    for sent in sentences:
        slen = len(sent)
        if buf_len + slen > max_chars and buf_len >= _MIN_CHUNK:
            flush()
        buf.append(sent)
        buf_len += slen + 1
        char_cursor += slen + 1

    flush()

    # 应用重叠：把上一段末尾 overlap 个字符并入下一段开头（不重复首段）
    if overlap > 0 and len(chunks) > 1:
        for i in range(1, len(chunks)):
            prev = chunks[i - 1].text
            tail = prev[-overlap:] if len(prev) > overlap else prev
            chunks[i].text = (tail + " " + chunks[i].text).strip()

    return chunks


def _hard_split_long(sentences: List[str], max_chars: int) -> List[str]:
    """对超过 max_chars 的超长句做硬切，保证单段不爆。"""
    out: List[str] = []
    for s in sentences:
        if len(s) <= max_chars:
            out.append(s)
            continue
        step = max(1, max_chars - 50)
        for i in range(0, len(s), step):
            out.append(s[i : i + step])
    return out


def format_time(seconds: float) -> str:
    """秒数 -> mm:ss。"""
    seconds = int(seconds)
    m, s = divmod(seconds, 60)
    if m >= 60:
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"
