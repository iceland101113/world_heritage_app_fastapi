from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Integer, Numeric, String, true
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class WorldHeritage(Base):
    """Maps the existing Rails table `world_heritages` (db/schema.rb in the original Rails repo).

    Columns are declared in the table's physical order: the public API returns
    them in this order, exactly as Rails' `as_json` does.
    """

    __tablename__ = "world_heritages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    unique_number: Mapped[int | None] = mapped_column(Integer)
    name_en: Mapped[str | None] = mapped_column(String)
    name_fr: Mapped[str | None] = mapped_column(String)
    short_description_en: Mapped[str | None] = mapped_column(String)
    short_description_fr: Mapped[str | None] = mapped_column(String)
    justification_en: Mapped[str | None] = mapped_column(String)
    justification_fr: Mapped[str | None] = mapped_column(String)
    date_inscribed: Mapped[int | None] = mapped_column(Integer)
    secondary_dates: Mapped[int | None] = mapped_column(Integer)
    danger: Mapped[int | None] = mapped_column(Integer)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    area_hectares: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    criteria_txt: Mapped[str | None] = mapped_column(String)
    category: Mapped[str | None] = mapped_column(String)
    states_name_en: Mapped[str | None] = mapped_column(String)
    states_name_fr: Mapped[str | None] = mapped_column(String)
    region_en: Mapped[str | None] = mapped_column(String)
    region_fr: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP(precision=6), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TIMESTAMP(precision=6), nullable=False)
    name_zh: Mapped[str | None] = mapped_column(String)
    states_name_zh: Mapped[str | None] = mapped_column(String)
    short_description_zh: Mapped[str | None] = mapped_column(String)
    region_zh: Mapped[str | None] = mapped_column(String)
    # UNESCO's own number for the site (`unique_number` is not); used by app/updater.py.
    id_no: Mapped[int | None] = mapped_column(Integer, unique=True)
    # False once UNESCO drops the site: `/heritages/{id}` still works, lists and counts leave it out.
    listed: Mapped[bool] = mapped_column(Boolean, server_default=true(), nullable=False)


# The API returns the same columns as before these two were added.
INTERNAL_COLUMNS = ("id_no", "listed")
COLUMN_NAMES: tuple[str, ...] = tuple(c.name for c in WorldHeritage.__table__.columns if c.name not in INTERNAL_COLUMNS)
