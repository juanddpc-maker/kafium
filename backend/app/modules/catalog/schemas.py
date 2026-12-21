from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

LOCALES = ("es-MX", "en-US")


class I18nText(BaseModel):
    """Text per locale. Spanish (es-MX) is required; English is optional."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    es_mx: str = Field(alias="es-MX", min_length=1, max_length=120)
    en_us: str | None = Field(default=None, alias="en-US", max_length=120)

    @field_validator("es_mx")
    @classmethod
    def _required(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Spanish text is required")
        return v

    @field_validator("en_us")
    @classmethod
    def _optional(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None

    def as_json(self) -> dict[str, str]:
        out = {"es-MX": self.es_mx}
        if self.en_us:
            out["en-US"] = self.en_us
        return out


class OptionalI18nText(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    es_mx: str | None = Field(default=None, alias="es-MX", max_length=600)
    en_us: str | None = Field(default=None, alias="en-US", max_length=600)

    def as_json(self) -> dict[str, str]:
        return {k: v for k, v in (("es-MX", self.es_mx), ("en-US", self.en_us)) if v}


class CategoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: I18nText
    display_order: int = Field(default=0, ge=0, le=10000)
    is_active: bool = True


class CategoryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    name: I18nText | None = None
    display_order: int | None = Field(default=None, ge=0, le=10000)
    is_active: bool | None = None


class ProductIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: str
    name: I18nText
    description: OptionalI18nText | None = None
    price_minor: int = Field(ge=0, le=100_000_000)
    sku: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._-]{1,40}$")
    is_active: bool = True
    is_loyalty_eligible: bool = False
    display_order: int = Field(default=0, ge=0, le=10000)


class ProductPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    category_id: str | None = None
    name: I18nText | None = None
    description: OptionalI18nText | None = None
    price_minor: int | None = Field(default=None, ge=0, le=100_000_000)
    sku: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._-]{1,40}$")
    is_active: bool | None = None
    is_loyalty_eligible: bool | None = None
    display_order: int | None = Field(default=None, ge=0, le=10000)


class ProductOut(BaseModel):
    id: str
    category_id: str
    name: dict[str, str]
    description: dict[str, str]
    price_minor: int
    sku: str | None
    is_active: bool
    is_loyalty_eligible: bool
    display_order: int
    version: int


class CategoryOut(BaseModel):
    id: str
    name: dict[str, str]
    display_order: int
    is_active: bool
    version: int
    products: list[ProductOut]


class CatalogOut(BaseModel):
    currency: str
    categories: list[CategoryOut]


class MenuProduct(BaseModel):
    id: str
    name: dict[str, str]
    description: dict[str, str]
    price_minor: int
    is_loyalty_eligible: bool


class MenuCategory(BaseModel):
    id: str
    name: dict[str, str]
    products: list[MenuProduct]


class MenuOut(BaseModel):
    currency: str
    categories: list[MenuCategory]
