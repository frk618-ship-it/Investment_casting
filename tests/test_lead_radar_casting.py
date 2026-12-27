"""The live lead radar configuration (精密鑄造): products, segments and accounts a casting seller works with."""

from datetime import date, timedelta

import pytest

from conftest import ROOT
from lead_radar.config import load_config
from lead_radar.signals import classify

ASOF = date(2026, 12, 20)


@pytest.fixture(scope="module")
def cfg():
    return load_config(ROOT / "config" / "lead_radar.yaml")


def sig(cfg, title, **kw):
    return classify(cfg, title=title, published=(ASOF - timedelta(days=1)).isoformat(), **kw)


def test_products_segments_and_accounts_fit_together(cfg):
    assert [p.key for p in cfg.products] == ["superalloy", "titanium", "aluminum", "steel", "cobalt"]
    assert cfg.settings.primary_segment == "tw_aero" and len(cfg.segments) == 7
    products = {p.key for p in cfg.products}
    for a in cfg.accounts:
        seg = cfg.segments[a.segment]
        assert a.subsegment in seg.subsegments, a.name
        assert set(a.fit) == products and all(0 <= v <= 3 for v in a.fit.values()), a.name
        assert a.industry in cfg.industries, a.name
    used = {(a.segment, a.subsegment) for a in cfg.accounts}
    assert used == {(k, sub) for k, s in cfg.segments.items() for sub in s.subsegments}  # no empty rows in the grid
    assert set(cfg.settings.estimate["tree"]) == set(cfg.segments)


def test_casting_news_is_classified(cfg):
    s = sig(cfg, "漢翔擴產航空引擎機匣 高溫合金鑄件需求增")
    assert "superalloy" in s.products and "aerospace" in s.industries.values() and "expansion" in s.intents
    s = sig(cfg, "Pump maker seeks supplier of stainless steel impeller castings")
    assert "steel" in s.products and "valve_pump" in s.industries.values()
    s = sig(cfg, "人工膝關節鈷鉻合金零件擴產")
    assert "cobalt" in s.products and "medical" in s.industries.values()


def test_paint_pigment_is_not_titanium(cfg):
    s = sig(cfg, "鈦白粉價格上漲 塗料廠擴產")
    assert s is None or "titanium" not in s.products


def test_casting_makers_are_not_customers(cfg):
    s = sig(cfg, "Howmet expands turbine blade casting capacity in Michigan")
    assert s is None or not any("Howmet" in o for o in s.orgs)
