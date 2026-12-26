# -*- coding: utf-8 -*-
"""D252 / C3 — le cout et le determinisme de /dca/projection."""
from __future__ import annotations
import time
from datetime import date, timedelta

from app.services.dca_projection import DEFAULT_DRAWS, SEED, project

jours = {date(2024, 1, 1) + timedelta(days=i): 0.0004 * ((-1) ** i)
         for i in range(750)}
ARGS = dict(present_value=12_000.0, monthly_contribution=300.0, months=120)

print(f"  tirages par defaut : {DEFAULT_DRAWS}, graine : {SEED}")
temps = []
for _ in range(5):
    t = time.perf_counter()
    a = project(jours, 6.0, **ARGS)
    temps.append(time.perf_counter() - t)
print(f"  temps de calcul PUR : min {min(temps)*1000:.0f} ms, "
      f"median {sorted(temps)[2]*1000:.0f} ms, max {max(temps)*1000:.0f} ms")

b = project(jours, 6.0, **ARGS)
import json
identique = json.dumps(a, default=str) == json.dumps(b, default=str)
print(f"  deux appels identiques rendent le MEME payload : {identique}")
c = project(jours, 6.0, seed=SEED + 1, **ARGS)
print(f"  une graine differente change le payload       : "
      f"{json.dumps(a, default=str) != json.dumps(c, default=str)}")
print(f"  la graine est SERVIE dans le payload          : {'seed' in a}")
med = sorted(temps)[2] * 1000
print(f"\n  --> C3 : {'TIENT (> 1 s)' if med > 1000 else 'REFUTE (< 100 ms)' if med < 100 else 'entre les deux'}")
