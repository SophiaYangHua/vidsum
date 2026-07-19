"""集中配置：从 .env 读取，全局复用。"""
import os
from pathlib import Path

from dotenv import load_dotenv

# 加载 .env（位于项目根目录 backend/ 的上一级）
load_dotenv()

# 项目根目录：backend/ 的父目录
BASE_DIR = Path(__file__).resolve().parent.parent


def _get_bool(value: str, default: bool = False) -> bool:
    return value.strip().lower() in ("1", "true", "yes", "on") if value else default


def _get_int(value: str, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class Settings:
    """运行时配置，所有模块统一从这里取值。"""

    # 大模型
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "deepseek-chat")

    # 分段
    SEGMENT_MAX_CHARS: int = _get_int(os.getenv("SEGMENT_MAX_CHARS", ""), 1500)
    SEGMENT_OVERLAP: int = _get_int(os.getenv("SEGMENT_OVERLAP", ""), 0)

    # 并发
    LLM_CONCURRENCY: int = _get_int(os.getenv("LLM_CONCURRENCY", ""), 4)

    # ASR
    WHISPER_MODEL: str = os.getenv("WHISPER_MODEL", "small")
    WHISPER_DEVICE: str = os.getenv("WHISPER_DEVICE", "cpu")
    WHISPER_COMPUTE_TYPE: str = os.getenv("WHISPER_COMPUTE_TYPE", "int8")

    # 存储与临时目录
    DB_PATH: str = os.getenv("DB_PATH", str(BASE_DIR / "vidsum.db"))
    TMP_DIR: str = os.getenv("TMP_DIR", str(BASE_DIR / "tmp"))

    @property
    def tmp_path(self) -> Path:
        p = Path(self.TMP_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p


# 全局单例
settings = Settings()
