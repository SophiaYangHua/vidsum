"""提取层：按平台分发，返回统一的 ExtractionResult。"""
from .asr import transcribe_audio
from .base import Extractor, ExtractionError
from .bilibili import BilibiliExtractor
from .douyin import DouyinExtractor

# 平台 -> 提取器类
_EXTRACTORS = {
    "bilibili": BilibiliExtractor,
    "douyin": DouyinExtractor,
}


def detect_platform(url: str) -> str:
    """根据链接识别平台。"""
    u = (url or "").lower()
    if "bilibili.com" in u or "b23.tv" in u or u.startswith("bv") or "bilibili" in u:
        return "bilibili"
    if "douyin.com" in u or "iesdouyin.com" in u or "v.douyin" in u:
        return "douyin"
    # BV 号直输（如 BV1xx...）
    if url.strip().lower().startswith("bv") and len(url.strip()) >= 10:
        return "bilibili"
    raise ExtractionError(f"无法识别视频平台，请使用 B站 或 抖音 链接：{url}")


def get_extractor(url: str) -> Extractor:
    """根据链接返回对应平台的提取器实例。"""
    platform = detect_platform(url)
    return _EXTRACTORS[platform](url, platform)


__all__ = [
    "Extractor",
    "ExtractionError",
    "BilibiliExtractor",
    "DouyinExtractor",
    "transcribe_audio",
    "detect_platform",
    "get_extractor",
]
