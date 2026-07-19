"""数据模型：提取结果、知识卡片、数据库记录。"""
from typing import List, Optional

from pydantic import BaseModel, Field


class Segment(BaseModel):
    """带时间戳的字幕/转写片段。"""

    start: float = 0.0
    end: float = 0.0
    text: str = ""


class ExtractionResult(BaseModel):
    """提取层输出：一段视频的字幕或语音转写结果。"""

    title: str = ""
    source: str = ""          # 原始链接
    platform: str = ""        # bilibili / douyin
    duration: float = 0.0
    method: str = "subtitle"  # subtitle / asr
    segments: List[Segment] = Field(default_factory=list)
    full_text: str = ""


class AnalyzeRequest(BaseModel):
    url: str


class TimelineItem(BaseModel):
    time: str = ""   # 形如 "12:30"
    label: str = ""


class KnowledgeCard(BaseModel):
    """大模型生成的结构化知识卡片。"""

    overview: str = ""
    key_points: List[str] = Field(default_factory=list)
    timeline: List[TimelineItem] = Field(default_factory=list)
    highlights: List[str] = Field(default_factory=list)
    questions: List[str] = Field(default_factory=list)
    suggestions: str = ""


class CardRecord(KnowledgeCard):
    """持久化后的卡片（含元数据）。"""

    id: int
    title: str = ""
    source: str = ""
    platform: str = ""
    url: str = ""
    raw_text: str = ""
    created_at: str = ""
