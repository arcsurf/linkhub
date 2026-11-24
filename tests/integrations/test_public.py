"""Conectores de datos públicos: se usan sin conexión, solo lectura, contra APIs simuladas."""

import socket

import httpx
import pytest

from app.core.errors import HubError
from app.sdk import public as pub

from .conftest import Router

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _no_cache():
    pub.clear_cache()
    yield
    pub.clear_cache()


def test_public_connectors_are_read_only_and_listed_as_public(ihub):
    public = [i for i in ihub.registry.integrations.values() if i.auth_type == "none"]
    assert len(public) >= 15
    assert all(a.side_effect == "read" for i in public for a in i.actions.values())
    st = ihub.connection_state(ihub._integration("wikipedia"))
    assert st["state"] == "public" and st["can_execute"] is True
    items = {i["integration_id"]: i for i in ihub.list_integrations(connected_only=True)["items"]}
    assert items["wikipedia"]["connection_state"] == "public"
    assert ihub.connect_app("wikipedia")["status"] == "connected"
    assert all(c["id"] != "wikipedia" for s in ihub.catalog.sections() for c in s["items"])


async def test_wikipedia_without_any_connection(ihub, api):
    api.add("GET", "https://es.wikipedia.org/api/rest_v1/page/summary/Buenos_Aires",
            {"title": "Buenos Aires", "extract": "Capital de Argentina.", "content_urls": {"desktop": {"page": "u"}}})
    out = await ihub.execute("wikipedia", "get_summary", {"title": "Buenos Aires"})
    assert out["output"]["extract"] == "Capital de Argentina." and out["connection_id"] is None
    assert "LinkHub" in api.last("GET", "https://es.wikipedia.org/api/rest_v1/page/summary/Buenos_Aires").headers["user-agent"]
    assert ihub.get_execution(out["execution_id"])["status"] == "succeeded"
    with pytest.raises(HubError):
        await ihub.execute("wikipedia", "search", {"query": "x", "lang": "es/../evil"})


async def test_open_meteo_geocodes_place_and_formats_forecast(ihub, api):
    api.add("GET", "https://geocoding-api.open-meteo.com/v1/search",
            {"results": [{"name": "Córdoba", "country": "Argentina", "latitude": -31.4, "longitude": -64.2}]})
    api.add("GET", "https://api.open-meteo.com/v1/forecast", {
        "timezone": "America/Argentina/Cordoba",
        "current": {"time": "t", "temperature_2m": 25, "weather_code": 0},
        "daily": {"time": ["2026-11-25"], "weather_code": [61], "temperature_2m_max": [30], "temperature_2m_min": [18],
                  "precipitation_sum": [2.1], "precipitation_probability_max": [70], "wind_speed_10m_max": [20]}})
    out = (await ihub.execute("open_meteo", "get_forecast", {"place": "Córdoba"}))["output"]
    assert out["current"]["summary"] == "Despejado" and out["daily"][0]["summary"] == "Lluvia leve"
    assert api.last("GET", "https://api.open-meteo.com/v1/forecast").url.params["latitude"] == "-31.4"


async def test_cache_avoids_repeated_calls(ihub, api):
    api.add("GET", "https://dolarapi.com/v1/dolares", [{"casa": "blue", "compra": 1000, "venta": 1020}])
    await ihub.execute("dolar_api", "get_dollar_rates", {})
    await ihub.execute("dolar_api", "get_dollar_rates", {})
    assert len([c for c in api.calls if c.url.host == "dolarapi.com"]) == 1


async def test_frankfurter_convert_and_validation(ihub, api):
    api.add("GET", "https://api.frankfurter.dev/v1/latest", {"date": "2026-11-24", "rates": {"EUR": 0.9}})
    out = (await ihub.execute("frankfurter", "convert", {"amount": 100, "from": "usd", "to": "eur"}))["output"]
    assert out["result"] == 90.0 and out["rate"] == 0.9
    with pytest.raises(HubError):
        await ihub.execute("frankfurter", "convert", {"amount": 1, "from": "dólar", "to": "EUR"})


async def test_hacker_news_top_stories(ihub, api):
    api.add("GET", "https://hacker-news.firebaseio.com/v0/topstories.json", [1, 2, 3])
    for i in (1, 2):
        api.add("GET", f"https://hacker-news.firebaseio.com/v0/item/{i}.json", {"id": i, "title": f"T{i}", "score": 10})
    out = (await ihub.execute("hacker_news", "top_stories", {"limit": 2}))["output"]
    assert [s["title"] for s in out["stories"]] == ["T1", "T2"]


async def test_arxiv_parses_atom(ihub, api):
    atom = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
      <entry><id>http://arxiv.org/abs/2401.00001v1</id><title>Un  paper
      </title><summary>Resumen.</summary><published>2024-01-01</published>
      <author><name>Ana</name></author><link title="pdf" href="http://arxiv.org/pdf/2401.00001v1"/>
      <category term="cs.AI"/></entry></feed>"""
    api.add("GET", "https://export.arxiv.org/api/query", httpx.Response(200, text=atom))
    out = (await ihub.execute("arxiv", "search_papers", {"query": "agentes"}))["output"]
    p = out["papers"][0]
    assert p["title"] == "Un paper" and p["authors"] == ["Ana"] and p["arxiv_id"] == "2401.00001v1"
    assert api.last("GET", "https://export.arxiv.org/api/query").url.params["search_query"] == "all:agentes"


async def test_xml_bombs_are_rejected(ihub, api):
    bomb = ('<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
            '<feed xmlns="http://www.w3.org/2005/Atom"><title>&b;</title></feed>')
    api.add("GET", "https://export.arxiv.org/api/query", httpx.Response(200, text=bomb))
    with pytest.raises(HubError) as e:
        await ihub.execute("arxiv", "search_papers", {"query": "x"})
    assert "XML" in e.value.message


async def test_rss_reads_rss_and_atom(ihub, api, monkeypatch):
    async def fake_dns(self, host, port, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
    monkeypatch.setattr("asyncio.base_events.BaseEventLoop.getaddrinfo", fake_dns)
    rss = """<rss version="2.0"><channel><title>Blog</title>
      <item><title>Hola</title><link>https://blog.example.com/1</link><description>&lt;p&gt;Texto &lt;b&gt;bold&lt;/b&gt;&lt;/p&gt;</description></item>
    </channel></rss>"""
    api.add("GET", "https://blog.example.com/feed", httpx.Response(200, text=rss))
    out = (await ihub.execute("rss", "read_feed", {"url": "https://blog.example.com/feed"}))["output"]
    assert out["feed_title"] == "Blog" and out["items"][0]["summary"] == "Texto bold"
    api.add("GET", "https://blog.example.com/redir", httpx.Response(302, headers={"location": "/feed"}))
    out = (await ihub.execute("rss", "read_feed", {"url": "https://blog.example.com/redir"}))["output"]
    assert out["items"][0]["link"] == "https://blog.example.com/1"


@pytest.mark.parametrize("url", ["http://127.0.0.1/feed", "http://localhost:8080/", "http://10.0.0.5/x",
                                 "http://192.168.0.221/", "http://169.254.169.254/latest/meta-data/",
                                 "http://[::1]/", "file:///etc/passwd"])
async def test_rss_blocks_internal_addresses(ihub, api, url):
    with pytest.raises(HubError) as e:
        await ihub.execute("rss", "read_feed", {"url": url})
    assert e.value.code == "action_failed"
    assert not api.calls  # nunca llegó a pedir nada


async def test_rss_blocks_redirect_to_internal(ihub, api, monkeypatch):
    real = {"evil.example.com": "93.184.216.34", "internal.example.com": "10.1.2.3"}

    async def fake_dns(self, host, port, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (real[host], port))]
    monkeypatch.setattr("asyncio.base_events.BaseEventLoop.getaddrinfo", fake_dns)
    api.add("GET", "https://evil.example.com/feed",
            httpx.Response(302, headers={"location": "http://internal.example.com/admin"}))
    with pytest.raises(HubError) as e:
        await ihub.execute("rss", "read_feed", {"url": "https://evil.example.com/feed"})
    assert "privada" in e.value.message
    assert all(c.url.host != "internal.example.com" for c in api.calls)


async def test_registry_rejects_public_connector_with_writes():
    from app.core.registry import Registry, RegistryError, _validate
    from app.sdk import Action, Integration
    from app.sdk.schema import EMPTY

    async def h(ctx, data):
        return {}
    bad = Integration(id="x", name="X", description="", auth_type="none", category="public",
                      actions={"w": Action("w", "", "write", EMPTY, h)})
    with pytest.raises(RegistryError):
        _validate(bad, "x", Registry())


async def test_world_bank_indicator_shortcut(ihub, api):
    api.add("GET", "https://api.worldbank.org/v2/country/AR/indicator/FP.CPI.TOTL.ZG",
            [{"page": 1}, [{"indicator": {"value": "Inflation"}, "country": {"value": "Argentina"},
                            "date": "2024", "value": 219.9}]])
    out = (await ihub.execute("world_bank", "get_indicator", {"country": "ar", "indicator": "inflation"}))["output"]
    assert out["code"] == "FP.CPI.TOTL.ZG" and out["values"] == [{"year": "2024", "value": 219.9}]
    api.add("GET", "https://api.worldbank.org/v2/country/XX", [{"message": [{"value": "Invalid value"}]}])
    with pytest.raises(HubError):
        await ihub.execute("world_bank", "get_country", {"country": "XX"})
