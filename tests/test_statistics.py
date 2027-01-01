import unittest
from unittest.mock import patch

from cachelib import SimpleCache

from app.app import create_app
from app.extensions import db
from app.models.orm.lego import (
    Base,
    Color,
    GenericSet,
    GenericSetPart,
    Part,
    PartCategory,
    Theme,
    Year,
)
from app.services.statistics import StatisticsService


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        config = {
            "MISSABRICK_SQLALCHEMY_DATABASE_URI": "sqlite://",
            "MISSABRICK_SENDGRID_API_KEY": "unused",
            "MISSABRICK_CELERY__BROKER_URL": "memory://",
            "MISSABRICK_CELERY__RESULT_BACKEND": "cache+memory://",
            "MISSABRICK_DEMO_ACCOUNT_NAME": "",
            "MISSABRICK_DEMO_ACCOUNT_EMAIL": "",
            "MISSABRICK_DEMO_ACCOUNT_PASSWORD": "",
        }
        with (
            patch.dict("os.environ", config),
            patch("app.app.FileSystemCache", return_value=SimpleCache()),
        ):
            app = create_app()
        app.config["TESTING"] = True
        self.enterContext(app.app_context())
        Base.metadata.create_all(db.engine)
        self.client = app.test_client()

    def populate(self):
        db.session.add_all(
            [
                Theme(id=1, name="Space"),
                Theme(id=2, name="Town"),
                Color(id=0, name="Black", rgb="000000", is_trans=False),
                Color(id=1, name="Red", rgb="cc0000", is_trans=False),
                Year(id=2020, name=2020),
                Year(id=2021, name=2021),
                PartCategory(id=1, name="Bricks"),
                Part(id="1", name="Brick", material="ABS", category_id=1),
                Part(id="2", name="Tile", material="ABS", category_id=1),
            ]
        )
        for key, year, theme in [
            ("A", 2020, 1),
            ("B", 2021, 1),
            ("C", 2021, 2),
            ("D", 2021, 2),
            ("figure", None, None),
        ]:
            db.session.add(
                GenericSet(
                    id=key,
                    name=key,
                    num_parts=0,
                    img_url="",
                    theme_id=theme,
                    year_id=year,
                    is_minifig=key == "figure",
                )
            )
        for key, part, color, quantity, spare in [
            ("A", "1", 0, 3, False),
            ("A", "2", 0, 2, False),
            ("A", "1", 1, 4, False),
            ("B", "1", 1, 1, False),
            ("C", "2", 0, 3, False),
            ("B", "2", 0, 25, True),
            ("figure", "2", 0, 20, False),
        ]:
            db.session.add(
                GenericSetPart(
                    set_id=key,
                    part_id=part,
                    color_id=color,
                    quantity=quantity,
                    is_spare=spare,
                    img_url="",
                )
            )
        db.session.commit()

    def test_empty_and_partial_page(self):
        full = self.client.get("/statistics/")
        self.assertEqual(full.status_code, 200)
        self.assertIn(b"No sets", full.data)
        self.assertIn(b"<nav", full.data)
        partial = self.client.get(
            "/statistics/", headers={"HX-Request": "true", "HX-Target": "content"}
        )
        self.assertEqual(partial.status_code, 200)
        self.assertNotIn(b"<nav", partial.data)
        self.assertIn(b"Catalog statistics", partial.data)

    def test_counts_sets_once_and_sums_pieces(self):
        self.populate()
        report = StatisticsService(db.session).summary(None, None)
        self.assertEqual(report["set_count"], 4)
        self.assertEqual(
            [(r.name, r.sets) for r in report["themes"]], [("Space", 2), ("Town", 2)]
        )
        self.assertEqual(
            [(r.name, r.pieces, r.sets) for r in report["colors"]],
            [("Black", 8, 2), ("Red", 5, 2)],
        )
        self.assertEqual(
            [(r.name, r.pieces) for r in report["parts"]], [("Brick", 8), ("Tile", 5)]
        )
        self.assertEqual(
            [(r.year, r.sets, r.themes, r.colors) for r in report["years"]],
            [(2021, 3, 2, 2), (2020, 1, 1, 2)],
        )

    def test_filters_can_be_combined_and_zero_is_a_color(self):
        self.populate()
        report = StatisticsService(db.session).summary(1, 0)
        self.assertEqual(report["set_count"], 1)
        self.assertEqual([(r.name, r.pieces) for r in report["colors"]], [("Black", 5)])
        self.assertEqual([(r.year, r.sets) for r in report["years"]], [(2020, 1)])
        page = self.client.get("/statistics/?theme=1&color=0")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Black", page.data)
        self.assertIn(b"Brick", page.data)
        self.assertIn(b"No sets", self.client.get("/statistics/?theme=2&color=1").data)

    def test_missing_year_has_its_own_row_without_inventory(self):
        db.session.add(
            GenericSet(id="X", name="Box", num_parts=0, is_minifig=False, img_url="")
        )
        db.session.commit()
        report = StatisticsService(db.session).summary(None, None)
        self.assertEqual(report["set_count"], 1)
        self.assertIsNone(report["years"][0].year)
        self.assertEqual(report["years"][0].themes, 0)
        self.assertEqual(report["piece_count"], 0)
        self.assertIn(b"Unknown", self.client.get("/statistics/").data)

    def test_invalid_filter_and_malformed_color(self):
        self.populate()
        self.assertEqual(self.client.get("/statistics/?theme=bad").status_code, 400)
        db.session.get(Color, 0).rgb = "invalid"
        db.session.commit()
        page = self.client.get("/statistics/?theme=1")
        self.assertIn(b"background-color: transparent", page.data)
        self.assertIn(b"Black", page.data)

    def test_distinguishes_themes_with_the_same_name(self):
        self.populate()
        db.session.add(Theme(id=3, name="Space"))
        db.session.commit()
        page = self.client.get("/statistics/")
        self.assertIn(b"Space (#1)", page.data)
        self.assertIn(b"Space (#3)", page.data)
        self.assertEqual(self.client.get("/statistics/?color=1234").status_code, 404)
        self.assertIn("HX-Target", page.vary)
        self.assertIn("HX-Request", page.vary)
