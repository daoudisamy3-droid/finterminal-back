"""La borne `MAX_LIMIT` de R27-1 reste sous la borne MESURÉE sur le gel.

Si la projection gagne un champ, la page pessimiste grossit : ce test le voit
avant que la route ne serve une page au-delà de 25 000 octets.
"""

from __future__ import annotations

import json

from app.services import fred_search as fs
from scripts import measure_recherche_fred_projection as probe


def test_retained_limit_fits_the_measured_bound():
    frozen = json.loads(probe.FROZEN.read_text(encoding="utf-8"))
    result = probe.measure(frozen)
    assert result["rows_projected"] == result["rows_raw"] == 494
    assert fs.MAX_LIMIT <= result["limit_bound"]
    assert result["pessimistic_page_bytes_at_retained"] <= fs.PAGE_MAX_BYTES
    assert result["worst_served_page_20_bytes"] <= fs.PAGE_MAX_BYTES


def test_committed_freeze_matches_a_replay():
    frozen = json.loads(probe.FROZEN.read_text(encoding="utf-8"))
    committed = json.loads(probe.OUT.read_text(encoding="utf-8"))
    assert probe.measure(frozen) == committed
