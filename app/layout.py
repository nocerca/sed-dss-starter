"""Bounded internal page evidence; never a claim of identical Microsoft Word layout."""
import json

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import Settings


class LayoutLine(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    text: str = Field(max_length=3000)
    bbox: list[float] = Field(min_length=4, max_length=4)
    baseline: float
    fonts: list[str] = Field(max_length=20)
    sizes: list[float] = Field(max_length=20)


class LayoutPage(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    number: int = Field(ge=1, le=30)
    width_pt: float = Field(gt=0, le=3000)
    height_pt: float = Field(gt=0, le=3000)
    lines: list[LayoutLine] = Field(max_length=1500)
    image_boxes: list[tuple[float, float, float, float]] = Field(default_factory=list, max_length=300)
    page_counter_unresolved: bool = False


class LayoutResult(BaseModel):
    model_config = ConfigDict(extra='forbid')
    engine: str = Field(max_length=100)
    pages: list[LayoutPage] = Field(max_length=30)
    original_word_layout_verified: bool = False
    external_resources_loaded: bool = False
    single_line_heights: dict[str, float] = Field(default_factory=dict, max_length=30)


class LayoutError(RuntimeError):
    """Public message without source text, response bodies or local paths."""


async def inspect_layout(settings: Settings, data: bytes) -> LayoutResult:
    if not settings.layout_enabled:
        raise LayoutError('Проверка раскладки выключена; геометрия страницы не проверена.')
    if settings.layout_base_url != 'http://renderer:8082':
        raise LayoutError('Раскладка допускается только во внутреннем сервисе renderer.')
    try:
        async with httpx.AsyncClient(timeout=settings.layout_timeout_seconds,
                                     follow_redirects=False, trust_env=False) as client:
            async with client.stream('POST', settings.layout_base_url + '/inspect',
                files={'file': ('letter.docx', data, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')}) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 4 * 1024 * 1024:
                        raise LayoutError('Результат раскладки превысил предел; локальные правила сохранены.')
        result = LayoutResult.model_validate(json.loads(body))
        if result.external_resources_loaded or not result.pages:
            raise LayoutError('Рендерер не подтвердил безопасную непустую раскладку.')
        return result
    except (httpx.HTTPError, ValueError, ValidationError):
        raise LayoutError('Локальная раскладка не получена. Доступные правила сохранены; геометрию проверьте вручную.') from None
