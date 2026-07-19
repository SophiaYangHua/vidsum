"""提取器抽象基类与异常。"""
from abc import ABC, abstractmethod

from ..schemas import ExtractionResult


class ExtractionError(Exception):
    """提取失败时抛出。"""


class Extractor(ABC):
    """各平台提取器的统一接口。"""

    def __init__(self, url: str, platform: str):
        self.url = url
        self.platform = platform

    @abstractmethod
    def extract(self) -> ExtractionResult:
        """执行提取，返回统一的 ExtractionResult。"""
        raise NotImplementedError
