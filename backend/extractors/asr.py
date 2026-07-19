"""本地语音识别（ASR）封装：基于 faster-whisper，惰性加载、线程安全。

用于两类场景：
  1. 抖音视频（无字幕 API），需先下载音频再转写；
  2. B站视频没有可用字幕时的兜底方案。
"""
import threading
from typing import Dict, List

from ..config import settings
from .base import ExtractionError

# 模型全局缓存，避免重复加载（模型较大）
_model = None
_model_lock = threading.Lock()


def _load_model():
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError as e:  # pragma: no cover
                    raise ExtractionError(
                        "未安装 faster-whisper，请执行：pip install faster-whisper"
                    ) from e
                _model = WhisperModel(
                    settings.WHISPER_MODEL,
                    device=settings.WHISPER_DEVICE,
                    compute_type=settings.WHISPER_COMPUTE_TYPE,
                )
    return _model


def transcribe_audio(audio_path: str) -> List[Dict]:
    """对音频文件做语音识别，返回带时间戳的分段列表。

    返回: [{"start": float, "end": float, "text": str}, ...]
    """
    if not audio_path or not __import__("os").path.exists(audio_path):
        raise ExtractionError(f"音频文件不存在，无法转写：{audio_path}")

    model = _load_model()
    segments, _info = model.transcribe(
        audio_path,
        beam_size=5,
        language="zh",  # 中文视频为主，显式指定可提速并提升准确率
        vad_filter=True,
    )
    results: List[Dict] = []
    for seg in segments:
        text = (seg.text or "").strip()
        if text:
            results.append({"start": round(seg.start, 1), "end": round(seg.end, 1), "text": text})
    if not results:
        raise ExtractionError("语音识别未产生任何文本，请检查音频或换用更大的 Whisper 模型。")
    return results
