from typing import Any, Protocol

from app.interfaces.services.service import IService


class IStatisticsService(IService, Protocol):
    def summary(self, theme: int | None, color: int | None) -> dict[str, Any]: ...
