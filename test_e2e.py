"""端到端验证：MOCK 模式 + 假提取器，绕过真实网络/大模型，验证全栈。"""
import os
os.environ["MOCK_LLM"] = "1"
os.environ["DB_PATH"] = "/workspace/vidsum/_test.db"

import json
import sys
sys.path.insert(0, "/workspace/vidsum")

from fastapi.testclient import TestClient
from unittest.mock import patch

from backend.main import app
from backend import db
from backend.schemas import ExtractionResult, Segment
from backend.pipeline.segmenter import segment_text, format_time


# ---- 假提取器：产出一段长中文文本 ----
def fake_extract(self):
    parts = [
        f"第{i}点：人工智能正在改变软件开发方式，自动补全与代码生成显著提升效率。"
        for i in range(24)
    ] + [
        f"第{j}点：大模型训练需要大量数据与算力，推理成本随参数规模上升。"
        for j in range(24)
    ]
    text = "。".join(parts) + "。"
    segs = [
        Segment(start=float(i * 8), end=float((i + 1) * 8), text=p)
        for i, p in enumerate(parts)
    ]
    return ExtractionResult(
        title="【测试】人工智能与大模型入门",
        source=self.url,
        platform=self.platform,
        duration=len(parts) * 8,
        method="subtitle",
        segments=segs,
        full_text=text,
    )


FakeExtractor = type("FakeExtractor", (), {"__init__": lambda s, url, platform: setattr(s, "url", url) or setattr(s, "platform", platform), "extract": fake_extract})


def test_segmenter():
    text = "。".join([f"句子{i}关于机器学习的基本概念与应用场景。" for i in range(40)]) + "。"
    chunks = segment_text(text, max_chars=1500, overlap=0)
    assert len(chunks) >= 1, "分段失败"
    print(f"[OK] segmenter: 长文本切分为 {len(chunks)} 段，首段 {len(chunks[0].text)} 字，时间 {format_time(chunks[0].start)}-{format_time(chunks[0].end)}")
    return chunks


def test_full_app():
    db.init_db()  # 确保测试库表已建
    with patch("backend.main.get_extractor", lambda url: FakeExtractor(url, "bilibili")):
        client = TestClient(app)
        events = []
        with client.stream("POST", "/api/analyze", json={"url": "https://www.bilibili.com/video/BVtest"}) as r:
            for line in r.iter_lines():
                if line and line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))
        assert events, "无 SSE 事件"
        last = events[-1]
        print(f"[OK] SSE 事件数={len(events)}，末态={last['stage']}")
        assert last["stage"] == "done", f"流水线未成功：{events}"
        cid = last["card_id"]

        # 读取卡片
        rec = client.get(f"/api/cards/{cid}").json()
        assert rec["overview"], "卡片概述为空"
        assert rec["key_points"], "关键要点为空"
        print(f"[OK] 卡片已生成：overview={rec['overview'][:30]!r} 要点数={len(rec['key_points'])} 时间线条数={len(rec['timeline'])}")

        # 导出 Markdown
        md = client.get(f"/api/export/{cid}?format=markdown")
        assert md.status_code == 200 and "# " in md.text, "Markdown 导出失败"
        print(f"[OK] Markdown 导出：{len(md.text)} 字符，含标题={'# ' in md.text}")

        # 导出 JSON
        js = client.get(f"/api/export/{cid}?format=json")
        assert js.status_code == 200, "JSON 导出失败"
        print(f"[OK] JSON 导出：{len(js.content)} 字节")

        # 列表 & 删除
        lst = client.get("/api/cards").json()
        assert any(c["id"] == cid for c in lst), "列表缺少新卡片"
        d = client.delete(f"/api/cards/{cid}")
        assert d.status_code == 200, "删除失败"
        print(f"[OK] 卡片列表 & 删除通过")
        return rec


if __name__ == "__main__":
    test_segmenter()
    test_full_app()
    print("\n✅ 端到端（MOCK）验证全部通过")
