"""End-to-End-Test in Home Assistant mit gemocktem Postfach."""

from datetime import datetime
import io
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.rewe_ebon.const import DOMAIN
from custom_components.rewe_ebon.mail import EbonMail

from .test_parser import BON


def _pdf(text: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Courier", 9)
    y = 800
    for line in text.strip("\n").splitlines():
        c.drawString(30, y, line)
        y -= 11
    c.save()
    return buf.getvalue()


@pytest.fixture
def pdfs() -> list[bytes]:
    out = [_pdf(BON)]
    sample = os.environ.get("REWE_SAMPLE_PDF")
    if sample and Path(sample).exists():
        out.append(Path(sample).read_bytes())
    return out


async def test_setup_and_sensors(
    recorder_mock, enable_custom_integrations, hass: HomeAssistant, pdfs: list[bytes]
) -> None:
    now = dt_util.now()
    mails = [
        EbonMail(uid=1, message_id="<a>", sender="alex@example.de", date=now, pdfs=pdfs[:1]),
        # gleicher Bon nochmal von der zweiten Person weitergeleitet -> darf nicht doppelt zählen
        EbonMail(uid=2, message_id="<b>", sender="kim@example.de", date=now, pdfs=pdfs[:1]),
    ]
    if len(pdfs) > 1:
        mails.append(
            EbonMail(uid=3, message_id="<c>", sender="kim@example.de", date=now, pdfs=pdfs[1:])
        )
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "imap_server": "imap.example.de",
            "imap_port": 993,
            "username": "bons@example.de",
            "password": "x",
            "folder": "INBOX",
        },
        options={
            "persons": "alex@example.de = Alex\nkim@example.de = Kim",
            "default_person": "Unbekannt",
            "scan_interval": 15,
        },
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.rewe_ebon.coordinator.fetch_new_mails",
        return_value=(mails, 3, 1),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    states = {s.entity_id: s for s in hass.states.async_all("sensor")}
    for eid in sorted(states):
        print(eid, states[eid].state)

    assert states["sensor.rewe_monatsuebersicht"].state == str(len(pdfs))
    nov = next(m for m in states["sensor.rewe_monatsuebersicht"].attributes["monate"]
               if m["monat"] == "2026-11")
    assert nov["total"] == 5.71
    assert nov["persons"] == {"Alex": 5.71}
    assert "sensor.rewe_kategorie_obst_gemuese" in states
    assert "sensor.rewe_person_kim" in states
    if len(pdfs) > 1:
        assert float(states["sensor.rewe_letzter_einkauf"].state) > 0
        print(states["sensor.rewe_letzter_einkauf"].attributes)

    await async_wait_recording_done(hass)
    stats = await hass.async_add_executor_job(
        statistics_during_period,
        hass,
        datetime(2026, 1, 1, tzinfo=dt_util.UTC),
        None,
        {"rewe_ebon:gesamt", "rewe_ebon:kategorie_alkohol", "rewe_ebon:person_alex"},
        "month",
        None,
        {"change", "sum"},
    )
    print(stats)
    gesamt = {dt_util.utc_from_timestamp(r["start"]).astimezone(dt_util.get_default_time_zone()).strftime("%Y-%m"): round(r["change"], 2)
              for r in stats["rewe_ebon:gesamt"]}
    assert gesamt["2026-11"] == 5.71
    assert round(stats["rewe_ebon:kategorie_alkohol"][-1]["sum"], 2) == 0.99

    # Markdown-Vorlagen aus dem Dashboard rendern
    import yaml
    from homeassistant.helpers.template import Template

    dash = yaml.safe_load(
        (Path(__file__).parents[1] / "dashboard" / "rewe_dashboard.yaml").read_text()
    )
    for section in dash["views"][0]["sections"]:
        for card in section["cards"]:
            if card["type"] == "markdown":
                out = Template(card["content"], hass).async_render(parse_result=False)
                with open("/tmp/t/rendered.md", "a") as fh:
                    fh.write(f"---- {card.get('title')}\n{out}\n")
                assert "Error" not in out

    # Produkt per Aktion zuordnen
    await hass.services.async_call(
        DOMAIN, "produkt_zuordnen", {"produkt": "KROMBACHER PILS", "kategorie": "Party"},
        blocking=True,
    )
    await hass.async_block_till_done()
    nov = next(m for m in hass.states.get("sensor.rewe_monatsuebersicht").attributes["monate"]
               if m["monat"] == "2026-11")
    assert nov["categories"]["Party"] == 0.99
    assert hass.states.get("sensor.rewe_kategorie_party") is not None

    # Seite "Produkte zuordnen": Auswahl + Knopf
    opts = hass.states.get("select.rewe_produkt").attributes["options"]
    assert "MINERALWASSER" in opts
    await hass.services.async_call(
        "select", "select_option",
        {"entity_id": "select.rewe_produkt", "option": "MINERALWASSER"}, blocking=True,
    )
    assert hass.states.get("select.rewe_kategorie").state == "Getränke"  # vorbelegt
    assert hass.states.get("select.rewe_produkt").attributes["aktuelle_kategorie"] == "Getränke"
    await hass.services.async_call(
        "text", "set_value",
        {"entity_id": "text.rewe_neue_kategorie", "value": "Wasser"}, blocking=True,
    )
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.rewe_zuordnen"}, blocking=True
    )
    await hass.async_block_till_done()
    nov = next(m for m in hass.states.get("sensor.rewe_monatsuebersicht").attributes["monate"]
               if m["monat"] == "2026-11")
    assert nov["categories"]["Wasser"] == 0.49
    assert hass.states.get("text.rewe_neue_kategorie").state == ""
    assert "Wasser" in hass.states.get("select.rewe_kategorie").attributes["options"]

    sub = yaml.safe_load(
        (Path(__file__).parents[1] / "dashboard" / "rewe_ansicht_zuordnen.yaml").read_text()
    )
    for section in sub["sections"]:
        for card in section["cards"]:
            if card["type"] == "markdown":
                out = Template(card["content"], hass).async_render(parse_result=False)
                with open("/tmp/t/rendered.md", "a") as fh:
                    fh.write(f"---- zuordnen\n{out}\n")

    # Löschen + Neu kategorisieren
    await hass.services.async_call(DOMAIN, "neu_kategorisieren", blocking=True)
    await hass.services.async_call(
        DOMAIN, "bon_loeschen", {"bon_id": "1234-2-4711-202611031823"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.rewe_monatsuebersicht").state == str(len(pdfs) - 1)
    await async_wait_recording_done(hass)
