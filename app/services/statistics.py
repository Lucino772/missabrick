from collections import Counter
from typing import Any

import sqlalchemy as sa
from injector import inject
from sqlalchemy.orm import scoped_session

from app.models.orm.lego import Color, GenericSet, GenericSetPart, Part, Theme, Year


@inject
class StatisticsService:
    def __init__(self, db_session: scoped_session):
        self.session = db_session

    def summary(self, theme: int | None, color: int | None) -> dict[str, Any]:
        # Keep sets with an empty inventory. A spare must not make a set match a color.
        sets = sa.select(GenericSet).where(GenericSet.is_minifig.is_(False))
        if theme is not None:
            sets = sets.where(GenericSet.theme_id == theme)
        non_spare = sa.and_(
            GenericSetPart.set_id == GenericSet.id, GenericSetPart.is_spare.is_(False)
        )
        inventory = sets.join(GenericSetPart, non_spare)
        if color is not None:
            inventory = inventory.where(GenericSetPart.color_id == color)
            history = inventory
        else:
            history = sets.outerjoin(GenericSetPart, non_spare)

        set_count = sa.func.count(sa.distinct(GenericSet.id)).label("sets")
        pieces = sa.func.sum(GenericSetPart.quantity).label("pieces")
        years = self.session.execute(
            history.outerjoin(GenericSet.year)
            .with_only_columns(
                Year.name.label("year"),
                sa.func.coalesce(pieces, 0).label("pieces"),
                set_count,
                sa.func.count(sa.distinct(GenericSet.theme_id)).label("themes"),
                sa.func.count(sa.distinct(GenericSetPart.color_id)).label("colors"),
            )
            .group_by(Year.name)
            .order_by(Year.name.desc())
        ).all()

        themes = self.session.execute(
            (sets if color is None else inventory)
            .join(GenericSet.theme)
            .with_only_columns(Theme.id, Theme.name, set_count)
            .group_by(Theme.id, Theme.name)
            .order_by(set_count.desc(), Theme.name, Theme.id)
        ).all()

        colors = self.session.execute(
            inventory.join(GenericSetPart.color)
            .with_only_columns(Color.id, Color.name, Color.rgb, set_count, pieces)
            .group_by(Color.id, Color.name, Color.rgb)
            .order_by(pieces.desc(), Color.name, Color.id)
        ).all()

        # Group by ID first so the database only needs to look up each part name once.
        usage = (
            inventory.with_only_columns(GenericSetPart.part_id, pieces)
            .group_by(GenericSetPart.part_id)
            .subquery()
        )
        parts = self.session.execute(
            sa.select(Part.id, Part.name, usage.c.pieces)
            .join(usage, Part.id == usage.c.part_id)
            .order_by(usage.c.pieces.desc(), Part.name, Part.id)
            .limit(10)
        ).all()

        choices = self.session.execute(
            sa.select(Theme.id, Theme.name).order_by(Theme.name, Theme.id)
        ).all()
        names = Counter(choice.name for choice in choices)

        return {
            "set_count": sum(row.sets for row in years),
            "piece_count": sum(row.pieces for row in colors),
            "themes": themes,
            "colors": colors,
            "parts": parts,
            "years": years,
            "theme_choices": {
                key: f"{name} (#{key})" if names[name] > 1 else name
                for key, name in choices
            },
            "color_choices": dict(
                self.session.execute(
                    sa.select(Color.id, Color.name).order_by(Color.name, Color.id)
                ).all()
            ),
        }
