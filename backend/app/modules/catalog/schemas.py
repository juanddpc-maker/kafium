from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


def _short_name(v: I18nText) -> I18nText:
    if len(v.es_mx) > 60 or (v.en_us and len(v.en_us) > 60):
        raise ValueError("name too long (max 60)")
    return v


class ModifierGroupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: I18nText
    selection: Literal["SINGLE", "MULTIPLE"] = "SINGLE"
    is_required: bool = False
    max_select: int = Field(default=1, ge=1, le=20)
    display_order: int = Field(default=0, ge=0, le=10000)

    _n = field_validator("name")(_short_name)

    @model_validator(mode="after")
    def _single_means_one(self) -> ModifierGroupIn:
        if self.selection == "SINGLE":
            self.max_select = 1
        return self


class ModifierGroupPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    name: I18nText | None = None
    is_required: bool | None = None
    max_select: int | None = Field(default=None, ge=1, le=20)
    display_order: int | None = Field(default=None, ge=0, le=10000)

    @field_validator("name")
    @classmethod
    def _n(cls, v: I18nText | None) -> I18nText | None:
        return _short_name(v) if v is not None else None


class ModifierOptionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: I18nText
    price_delta_minor: int = Field(default=0, ge=0, le=10_000_000)
    is_default: bool = False
    display_order: int = Field(default=0, ge=0, le=10000)

    _n = field_validator("name")(_short_name)


class ModifierOptionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    name: I18nText | None = None
    price_delta_minor: int | None = Field(default=None, ge=0, le=10_000_000)
    is_default: bool | None = None
    is_active: bool | None = None
    display_order: int | None = Field(default=None, ge=0, le=10000)

    @field_validator("name")
    @classmethod
    def _n(cls, v: I18nText | None) -> I18nText | None:
        return _short_name(v) if v is not None else None


def _size_name(v: I18nText) -> I18nText:
    if len(v.es_mx) > 40 or (v.en_us and len(v.en_us) > 40):
        raise ValueError("size name too long (max 40)")
    return v


class VariantIn(BaseModel):
    """One size of a product. `id` keeps an existing size; without it a new one is made."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    name: I18nText
    price_minor: int = Field(ge=0, le=100_000_000)
    is_default: bool = False

    _n = field_validator("name")(_size_name)


class ProductVariantsIn(BaseModel):
    """The product's full list of sizes, in display order. Empty = sold as itself."""

    model_config = ConfigDict(extra="forbid")

    variants: list[VariantIn] = Field(max_length=8)

    @model_validator(mode="after")
    def _unique_names(self) -> ProductVariantsIn:
        names = [v.name.es_mx.casefold() for v in self.variants]
        if len(names) != len(set(names)):
            raise ValueError("size names must be different")
        if sum(v.is_default for v in self.variants) > 1:
            raise ValueError("only one default size")
        return self


class VariantOut(BaseModel):
    id: str
    name: dict[str, str]
    price_minor: int
    is_default: bool


class GroupProductsIn(BaseModel):
    """Every product that offers this group (replaces the previous list)."""

    model_config = ConfigDict(extra="forbid")

    product_ids: list[str] = Field(max_length=500)


class ProductGroupsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group_ids: list[str] = Field(max_length=10)


class ModifierOptionOut(BaseModel):
    id: str
    name: dict[str, str]
    price_delta_minor: int
    is_default: bool
    is_active: bool = True
    version: int = 1


class ModifierGroupOut(BaseModel):
    id: str
    name: dict[str, str]
    selection: str
    is_required: bool
    max_select: int
    version: int = 1
    options: list[ModifierOptionOut]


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
    modifier_group_ids: list[str] = []
    variants: list[VariantOut] = []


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
    modifier_groups: list[ModifierGroupOut] = []


class MenuProduct(BaseModel):
    id: str
    name: dict[str, str]
    description: dict[str, str]
    price_minor: int
    is_loyalty_eligible: bool
    modifier_groups: list[ModifierGroupOut] = []
    variants: list[VariantOut] = []


class MenuCategory(BaseModel):
    id: str
    name: dict[str, str]
    products: list[MenuProduct]


class MenuOut(BaseModel):
    currency: str
    categories: list[MenuCategory]
