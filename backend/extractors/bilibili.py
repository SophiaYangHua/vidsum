"""B站提取器：优先走字幕 API，无字幕时回退到本地 ASR。"""
import os
import re
import time

import requests

from ..config import settings
from ..schemas import ExtractionResult, Segment
from .asr import transcribe_audio
from .base import ExtractionError, Extractor

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Referer": "https://www.bilibili.com",
}
# 可选：部分视频/账号限流时，可在 .env 配置 BILI_COOKIE 提升成功率
_COOKIE = os.getenv("BILI_COOKIE")
if _COOKIE:
    _HEADERS["Cookie"] = _COOKIE
_TIMEOUT = 20


def _http_get(url: str, params: dict | None = None) -> dict:
    try:
        resp = requests.get(url, params=params, headers=_HEADERS, timeout=_TIMEOUT)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as e:
        raise ExtractionError(f"请求 B站接口失败：{e}") from e
    except ValueError as e:
        raise ExtractionError("B站接口返回非 JSON 数据") from e


def _resolve_bvid(url: str) -> str:
    """从各种形态的链接中解析出 BV 号。"""
    raw = url.strip()

    # 1) 直接含 BV 号
    m = re.search(r"(BV[0-9A-Za-z]+)", raw)
    if m:
        return m.group(1)

    # 2) av 号 -> 通过 view 接口转换为 bvid
    m = re.search(r"(?:av|AV)(\d+)", raw)
    if m:
        data = _http_get(
            "https://api.bilibili.com/x/web-interface/view",
            params={"aid": m.group(1)},
        )
        if data.get("code") == 0 and data.get("data", {}).get("bvid"):
            return data["data"]["bvid"]
        raise ExtractionError(f"无法解析 av 号：{raw}")

    # 3) 短链 b23.tv -> 跟随重定向拿到最终页面再解析
    if "b23.tv" in raw or "bilibili.com" in raw:
        try:
            resp = requests.get(
                raw, headers=_HEADERS, timeout=_TIMEOUT, allow_redirects=True
            )
            m2 = re.search(r"(BV[0-9A-Za-z]+)", resp.url)
            if m2:
                return m2.group(1)
        except requests.RequestException as e:
            raise ExtractionError(f"解析 B站短链失败：{e}") from e

    raise ExtractionError(f"无法从链接中识别 B站 BV 号：{raw}")


def _fetch_subtitle_text(subtitle_url: str) -> list[Segment]:
    """拉取字幕 JSON 并转为 Segment 列表。"""
    if subtitle_url.startswith("//"):
        subtitle_url = "https:" + subtitle_url
    data = _http_get(subtitle_url)
    body = data.get("body") or []
    segments: list[Segment] = []
    for item in body:
        content = (item.get("content") or "").replace("\n", " ").replace("\r", " ").strip()
        if content:
            segments.append(
                Segment(
                    start=float(item.get("from", 0.0)),
                    end=float(item.get("to", 0.0)),
                    text=content,
                )
            )
    return segments


def _pick_subtitle_url(data: dict) -> str | None:
    """优先 CC 字幕（中文），其次 AI 字幕。"""
    sub = data.get("subtitle") or {}
    subs = sub.get("subtitles") or []
    # CC 字幕优先选中文
    for s in subs:
        if str(s.get("lan", "")).lower() in ("zh", "cn", "chi", "zh-cn"):
            return s.get("subtitle_url")
    if subs:
        return subs[0].get("subtitle_url")
    # AI 字幕
    ai = data.get("ai_subtitle") or {}
    if ai.get("subtitle_url"):
        return ai.get("subtitle_url")
    return None


class BilibiliExtractor(Extractor):
    def extract(self) -> ExtractionResult:
        bvid = _resolve_bvid(self.url)

        # 获取视频元信息（cid / title / duration）
        view = _http_get(
            "https://api.bilibili.com/x/web-interface/view", params={"bvid": bvid}
        )
        if view.get("code") != 0:
            raise ExtractionError(f"B站未返回视频信息：{view.get('message')}")
        vdata = view["data"]
        title = vdata.get("title", bvid)
        cid = vdata.get("cid")
        duration = float(vdata.get("duration") or 0.0)

        # 获取字幕
        player = _http_get(
            "https://api.bilibili.com/x/player/wbi/v2",
            params={"bvid": bvid, "cid": cid},
        )
        pdata = player.get("data") or {}
        subtitle_url = _pick_subtitle_url(pdata)

        if subtitle_url:
            segments = _fetch_subtitle_text(subtitle_url)
            method = "subtitle"
        else:
            # 无字幕 -> 下载音频做本地 ASR
            segments = self._asr_fallback(bvid, cid)
            method = "asr"

        if not segments:
            raise ExtractionError("未能提取到任何字幕或转写文本。")

        full_text = " ".join(s.text for s in segments)
        return ExtractionResult(
            title=title,
            source=self.url,
            platform="bilibili",
            duration=duration,
            method=method,
            segments=segments,
            full_text=full_text,
        )

    def _asr_fallback(self, bvid: str, cid: int) -> list[Segment]:
        """无字幕时：下载音频并用本地 Whisper 转写。"""
        try:
            import yt_dlp
        except ImportError as e:
            raise ExtractionError(
                "该视频无字幕且未安装 yt-dlp，无法转写。请执行 pip install yt-dlp"
            ) from e

        # 取播放地址（需 cid），用 yt-dlp 直接下载音频
        audio_path = str(settings.tmp_path / f"{bvid}.wav")
        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": str(settings.tmp_path / f"{bvid}.%(ext)s"),
            "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "wav"}
            ],
            "quiet": True,
            "no_warnings": True,
        }
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([self.url])
        except Exception as e:  # yt-dlp 错误类型较多，统一捕获
            raise ExtractionError(f"下载 B站音频失败：{e}") from e

        if not __import__("os").path.exists(audio_path):
            # 兜底：找同前缀的 wav 文件
            import glob
            matches = glob.glob(str(settings.tmp_path / f"{bvid}.*.wav"))
            if not matches:
                raise ExtractionError("音频下载后未找到文件，ASR 中止。")
            audio_path = matches[0]

        raw = transcribe_audio(audio_path)
        return [Segment(**r) for r in raw]
