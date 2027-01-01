import re

from flask import Blueprint, Request, abort, make_response, render_template
from flask.views import MethodView
from injector import inject

from app.extensions import htmx
from app.interfaces.services.statistics import IStatisticsService

blueprint = Blueprint("statistics", __name__, url_prefix="/statistics")


@blueprint.app_template_filter()
def color_hex(value: str) -> str:
    return f"#{value}" if re.fullmatch(r"[0-9a-fA-F]{6}", value) else "transparent"


@inject
class IndexView(MethodView):
    def __init__(self, request: Request, statistics: IStatisticsService):
        self._request = request
        self._statistics = statistics

    def _filter_id(self, name: str) -> int | None:
        value = self._request.args.get(name)
        if not value:
            return None
        if not re.fullmatch(r"-?[0-9]{1,10}", value):
            abort(400)
        return int(value)

    def get(self):
        theme = self._filter_id("theme")
        color = self._filter_id("color")
        summary = self._statistics.summary(theme, color)
        if (theme is not None and theme not in summary["theme_choices"]) or (
            color is not None and color not in summary["color_choices"]
        ):
            abort(404)
        template = (
            "partials/statistics/index.html"
            if htmx and htmx.target == "content"
            else "statistics.html"
        )
        response = make_response(
            render_template(template, theme=theme, color=color, **summary)
        )
        response.vary.update(["HX-Request", "HX-Target"])
        return response


blueprint.add_url_rule("/", view_func=IndexView.as_view("index"))
