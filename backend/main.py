"""FastAPI 入口：提供视频分析（SSE 流式进度）、卡片 CRUD、导出，并托管前端。

启动方式：
    cd vidsum
    python -m backend.main
或：
    uvicorn backend.main:app --reload --port 8000
"""
import asyncio
import json
import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .config import settings
from .extractors import ExtractionError, get_extractor
from .pipeline import LLMClient, build_card, segment_text, summarize_segments
from .schemas import AnalyzeRequest, CardRecord

app = FastAPI(title="VidSum", version="1.0.0")

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


# ---------------- 数据初始化 ----------------
@app.on_event("startup")
def _startup():
    db.init_db()


# ---------------- 分析流水线（SSE） ----------------
async def _run_pipeline(url: str, push):
    """执行完整流水线，并通过 push 实时上报进度事件。"""
    try:
        extractor = get_extractor(url)
        platform_name = "B站" if extractor.platform == "bilibili" else "抖音"
        await push(
            {"stage": "extracting", "message": f"正在从{platform_name}提取字幕/语音转写…"}
        )

        result = await asyncio.to_thread(extractor.extract)
        await push(
            {
                "stage": "extracted",
                "message": f"已提取 {len(result.segments)} 段文本（方式：{result.method}）",
            }
        )

        chunks = segment_text(
            result.full_text,
            result.segments,
            settings.SEGMENT_MAX_CHARS,
            settings.SEGMENT_OVERLAP,
        )
        if not chunks:
            raise ExtractionError("提取到的文本为空，无法总结。")

        await push({"stage": "segmenting", "message": f"已切分为 {len(chunks)} 段"})

        llm = LLMClient()

        def on_progress(done: int, total: int):
            asyncio.ensure_future(
                push(
                    {
                        "stage": "summarizing",
                        "message": f"正在总结第 {done}/{total} 段",
                        "current": done,
                        "total": total,
                    }
                )
            )

        summaries = await summarize_segments(chunks, llm, on_progress=on_progress)
        await push({"stage": "merging", "message": "正在合并生成知识卡片…"})

        card = await build_card(chunks, summaries, llm, result.duration)
        cid = db.save_card(
            result.title, result.source, result.platform, url, card, result.full_text
        )
        await push({"stage": "done", "message": "完成", "card_id": cid})
    except Exception as e:  # 统一兜底，避免流水线崩溃
        await push({"stage": "error", "message": f"处理失败：{e}"})


async def event_stream(url: str):
    queue: asyncio.Queue = asyncio.Queue()

    async def push(ev):
        await queue.put(ev)

    task = asyncio.create_task(_run_pipeline(url, push))
    try:
        while True:
            ev = await queue.get()
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            if ev.get("stage") in ("done", "error"):
                break
    finally:
        await task


@app.post("/api/analyze")
async def analyze(req: AnalyzeRequest):
    if not req.url or not req.url.strip():
        raise HTTPException(status_code=400, detail="请提供视频链接")
    return StreamingResponse(
        event_stream(req.url.strip()), media_type="text/event-stream"
    )


# ---------------- 卡片 CRUD ----------------
@app.get("/api/cards")
async def list_cards():
    return [c.model_dump() for c in db.list_cards()]


@app.get("/api/cards/{card_id}")
async def get_card(card_id: int):
    rec = db.get_card(card_id)
    if not rec:
        raise HTTPException(status_code=404, detail="卡片不存在")
    return rec.model_dump()


@app.delete("/api/cards/{card_id}")
async def delete_card(card_id: int):
    if not db.delete_card(card_id):
        raise HTTPException(status_code=404, detail="卡片不存在")
    return {"ok": True}


# ---------------- 导出 ----------------
def card_to_markdown(rec: CardRecord) -> str:
    L = []
    L.append(f"# {rec.title}")
    L.append("")
    L.append(f"- 来源：{rec.source}")
    L.append(f"- 平台：{rec.platform}")
    L.append(f"- 生成时间：{rec.created_at}")
    L.append("")
    L.append("## 一句话概述")
    L.append(rec.overview or "（无）")
    L.append("")
    L.append("## 核心要点")
    for p in rec.key_points:
        L.append(f"- {p}")
    L.append("")
    if rec.timeline:
        L.append("## 时间线")
        for t in rec.timeline:
            L.append(f"- **{t.time}** {t.label}")
        L.append("")
    if rec.highlights:
        L.append("## 金句 / 重要概念")
        for h in rec.highlights:
            L.append(f"- {h}")
        L.append("")
    if rec.questions:
        L.append("## 延伸思考")
        for q in rec.questions:
            L.append(f"- {q}")
        L.append("")
    if rec.suggestions:
        L.append("## 行动建议")
        L.append(rec.suggestions)
        L.append("")
    L.append("---")
    L.append("> 由 VidSum · 视频字幕智能总结与分析 生成")
    return "\n".join(L)


@app.get("/api/export/{card_id}")
async def export_card(card_id: int, format: str = "markdown"):
    rec = db.get_card(card_id)
    if not rec:
        raise HTTPException(status_code=404, detail="卡片不存在")
    if format == "json":
        return Response(
            content=rec.model_dump_json(),
            media_type="application/json",
            headers={"Content-Disposition": f"attachment; filename=card_{card_id}.json"},
        )
    md = card_to_markdown(rec)
    return Response(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=card_{card_id}.md"},
    )


@app.get("/api/health")
async def health():
    return {"status": "ok", "mock": (not settings.LLM_API_KEY)}


# ---------------- 前端静态资源 ----------------
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=False)
