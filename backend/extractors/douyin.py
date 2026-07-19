"""抖音提取器：无字幕 API，统一走「下载音频 + 本地 Whisper 转写」。

抖音分享链接常见形态：
  - https://v.douyin.com/xxxx/  （短链，需展开）
  - https://www.douyin.com/video/xxxx
  - https://iesdouyin.com/share/video/xxxx
部分视频需要登录态 Cookie，可通过环境变量 DOUYIN_COOKIES 指定 cookies.txt 路径。
"""
import glob
import os

import requests

from ..config import settings
from ..schemas import ExtractionResult, Segment
from .asr import transcribe_audio
from .base import ExtractionError, Extractor

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1"
    )
}
_TIMEOUT = 20


def _resolve_url(url: str) -> str:
    """展开抖音短链到真实地址。"""
    if "v.douyin.com" in url or url.startswith("http") and "douyin" not in url.split("/")[-1]:
        try:
            resp = requests.get(
                url, headers=_HEADERS, timeout=_TIMEOUT, allow_redirects=True
            )
            return resp.url
        except requests.RequestException as e:
            raise ExtractionError(f"展开抖音短链失败：{e}") from e
    return url


class DouyinExtractor(Extractor):
    def extract(self) -> ExtractionResult:
        real_url = _resolve_url(self.url)

        try:
            import yt_dlp
        except ImportError as e:
            raise ExtractionError(
                "未安装 yt-dlp，无法处理抖音视频。请执行 pip install yt-dlp"
            ) from e

        video_id = self._safe_id(real_url)
        wav_path = str(settings.tmp_path / f"{video_id}.wav")

        cookiefile = os.getenv("DOUYIN_COOKIES") or None
        ydl_opts = {
            "format": "bestaudio/best",
            "outtmpl": str(settings.tmp_path / f"{video_id}.%(ext)s"),
            "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "wav"}
            ],
            "quiet": True,
            "no_warnings": True,
            "cookiefile": cookiefile,
            "http_headers": _HEADERS,
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(real_url, download=True)
                title = (info or {}).get("title") or video_id
                duration = float((info or {}).get("duration") or 0.0)
        except Exception as e:  # yt-dlp 异常类型多样
            msg = str(e)
            if "Sign in" in msg or "login" in msg.lower():
                raise ExtractionError(
                    "该抖音视频需要登录才能下载，请在 .env 中配置 DOUYIN_COOKIES=cookies.txt"
                ) from e
            raise ExtractionError(f"下载抖音音频失败：{msg}") from e

        if not os.path.exists(wav_path):
            matches = glob.glob(str(settings.tmp_path / f"{video_id}.*.wav"))
            if not matches:
                raise ExtractionError("抖音音频下载后未找到文件，ASR 中止。")
            wav_path = matches[0]

        raw = transcribe_audio(wav_path)
        segments = [Segment(**r) for r in raw]
        full_text = " ".join(s.text for s in segments)
        return ExtractionResult(
            title=title,
            source=self.url,
            platform="douyin",
            duration=duration,
            method="asr",
            segments=segments,
            full_text=full_text,
        )

    @staticmethod
    def _safe_id(url: str) -> str:
        """从链接里取一个稳定的标识，用于临时文件命名。"""
        import re

        m = re.search(r"/video/(\d+)", url)
        if m:
            return m.group(1)
        m = re.search(r"(\w{6,})", url)
        return m.group(1) if m else "douyin"
