"""知识卡片生成：两段式总结流水线（项目核心）。

  阶段一（summarize_segments）：对每段字幕并发调用大模型，提炼要点；
  阶段二（build_card）：把所有段小结综合，再调用一次大模型，
                        输出结构化知识卡片（概述/要点/时间线/金句/问题/建议）。

无 API Key 时进入 MOCK 分支，用确定性逻辑拼装卡片，保证全链路可演示。
"""
import asyncio
import json
import re

from ..schemas import KnowledgeCard, TimelineItem
from .llm import LLMClient
from .segmenter import Chunk, format_time

# 阶段一：逐段总结
_SEGMENT_SYS = (
    "你是一个专业的视频笔记助手。用户会给你一段视频字幕文本，"
    "请提炼其中的核心要点，忽略寒暄、口播套话和重复内容。"
)
_SEGMENT_USER = (
    "请总结以下视频字幕片段，提取 3-6 个核心要点，每条以「• 」开头，语言精炼、信息密度高：\n\n"
    "{text}"
)

# 阶段二：合并成卡片
_MERGE_SYS = (
    "你是一个「知识卡片」生成器，擅长把零散的要点整理成结构清晰、"
    "便于复习与分享的知识卡片。请严格按要求的 JSON 结构输出。"
)
_MERGE_USER = (
    "以下是某视频各时间片段的总结：\n\n"
    "{summaries}\n\n"
    "视频总时长约 {duration} 秒。请综合上述内容，生成一张结构化知识卡片，"
    "并严格只返回如下 JSON（不要额外解释）：\n"
    "{schema}"
)

CARD_SCHEMA = {
    "overview": "一句话概述这个视频在讲什么（不超过 40 字）",
    "key_points": ["最重要的核心要点 1", "核心要点 2", "核心要点 3"],
    "timeline": [
        {"time": "mm:ss", "label": "该时间点/章节在讲什么（简短）"}
    ],
    "highlights": ["值得记住的金句或重要概念（1-3 条）"],
    "questions": ["由此可延伸思考的问题（1-3 条）"],
    "suggestions": "适合谁看、看完可以做什么（1-2 句）",
}


async def summarize_segments(
    chunks: list[Chunk], llm: LLMClient, on_progress=None
) -> list[str]:
    """阶段一：并发总结每个片段，返回每段的小结文本列表（保序）。

    on_progress(done, total) 在每段完成时回调，用于进度展示。
    """
    results: list[str | None] = [None] * len(chunks)

    async def _one(i: int, c: Chunk):
        return i, await llm.chat(
            [
                {"role": "system", "content": _SEGMENT_SYS},
                {"role": "user", "content": _SEGMENT_USER.format(text=c.text)},
            ]
        )

    tasks = [_one(i, c) for i, c in enumerate(chunks)]
    done = 0
    for coro in asyncio.as_completed(tasks):
        i, text = await coro
        results[i] = text
        done += 1
        if on_progress:
            on_progress(done, len(chunks))
    return results


async def build_card(
    chunks: list[Chunk], summaries: list[str], llm: LLMClient, duration: float = 0.0
) -> KnowledgeCard:
    """阶段二：合并段小结，生成结构化知识卡片。"""
    if llm.mock:
        return _mock_card(chunks, summaries, duration)

    summaries_text = "\n\n".join(
        f"【片段 {i + 1}】（{format_time(c.start)} - {format_time(c.end)}）\n{s}"
        for i, (c, s) in enumerate(zip(chunks, summaries))
    )
    messages = [
        {"role": "system", "content": _MERGE_SYS},
        {
            "role": "user",
            "content": _MERGE_USER.format(
                summaries=summaries_text,
                duration=int(duration),
                schema=json.dumps(CARD_SCHEMA, ensure_ascii=False, indent=2),
            ),
        },
    ]
    content = await llm.chat(messages, json_mode=True)
    return _parse_card(content)


def _parse_card(content: str) -> KnowledgeCard:
    """解析大模型返回的 JSON 为 KnowledgeCard，容错处理代码块与多余字符。"""
    text = content.strip()
    # 去掉可能的 ```json ... ``` 包裹
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end != -1:
        text = text[start : end + 1]
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # 极端情况下退化为概述
        return KnowledgeCard(overview=content[:200])
    # 时间线规整
    timeline = []
    for item in data.get("timeline") or []:
        if isinstance(item, dict) and item.get("label"):
            timeline.append(
                TimelineItem(time=str(item.get("time", "")), label=str(item.get("label", "")))
            )
    return KnowledgeCard(
        overview=str(data.get("overview", "")),
        key_points=[str(x) for x in (data.get("key_points") or []) if str(x).strip()],
        timeline=timeline,
        highlights=[str(x) for x in (data.get("highlights") or []) if str(x).strip()],
        questions=[str(x) for x in (data.get("questions") or []) if str(x).strip()],
        suggestions=str(data.get("suggestions", "")),
    )


def _mock_card(chunks: list[Chunk], summaries: list[str], duration: float) -> KnowledgeCard:
    """MOCK 分支：用确定性逻辑拼装卡片，便于无 key 演示。"""
    # 关键要点：把各段小结的 bullet 摊平
    key_points: list[str] = []
    for s in summaries:
        for line in s.splitlines():
            line = line.strip().lstrip("•").strip()
            if line:
                key_points.append(line)
    key_points = key_points[:8]

    # 时间线：取前若干片段的起点 + 片段首句
    timeline: list[TimelineItem] = []
    for c in chunks[:6]:
        label = c.text.strip().replace("\n", " ")
        label = (label[:28] + "…") if len(label) > 28 else label
        timeline.append(TimelineItem(time=format_time(c.start), label=label))

    # 金句/概念：从片段里截几段短文本
    highlights = [c.text.strip()[:40] for c in chunks[:2] if c.text.strip()]

    first = (summaries[0].splitlines()[0].lstrip("•").strip() if summaries else "")
    overview = f"（演示模式）视频共 {len(chunks)} 个片段，约 {format_time(duration)}。" + (
        ("主题：" + first[:30]) if first else ""
    )

    return KnowledgeCard(
        overview=overview,
        key_points=key_points or ["（演示模式）配置 API Key 后生成真实要点"],
        timeline=timeline,
        highlights=highlights,
        questions=["这部分内容可以如何应用到实际项目中？", "还有哪些相关主题值得深入？"],
        suggestions="配置 LLM_API_KEY（DeepSeek/OpenAI 等）即可获得真实总结。",
    )
