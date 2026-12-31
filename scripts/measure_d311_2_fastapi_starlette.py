"""D311-2 : le couple FastAPI / Starlette le plus bas qui ne porte aucun avis publié.

Rejouable : `.venv/Scripts/python -m scripts.measure_d311_2_fastapi_starlette`.
Lit pypi.org (métadonnées JSON) et l'API publique des avis GitHub ; n'installe
rien. Écrit `docs/phase0/d311-2-fastapi-starlette.json`. Sort en 3 sans rien
écrire si une des deux sources ne répond pas. Sortie ASCII (console cp1252).

Règle fixée avant la lecture :
- Starlette retenue = la plus basse version publiée qu'aucun avis ne vise ;
- FastAPI retenue = le dernier correctif de la PREMIÈRE mineure dont la borne
  `starlette` admet cette version, et dont `pydantic` admet l'épingle du dépôt.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

SORTIE = pathlib.Path("docs/phase0/d311-2-fastapi-starlette.json")
PYDANTIC_EPINGLE = (2, 9, 2)


def _get(url: str):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def _v(texte: str) -> tuple[int, ...] | None:
    if not re.fullmatch(r"\d+(\.\d+)*", texte):
        return None
    return tuple(int(x) for x in texte.split("."))


def _admet(spec: str, version: tuple[int, ...]) -> bool:
    for borne in spec.split(","):
        borne = borne.strip()
        m = re.match(r"(>=|<=|<|>|==|!=)\s*([\d.]+)", borne)
        if not m:
            continue
        op, cible = m.group(1), _v(m.group(2))
        ok = {
            ">=": version >= cible, "<=": version <= cible, "<": version < cible,
            ">": version > cible, "==": version == cible, "!=": version != cible,
        }[op]
        if not ok:
            return False
    return True


def _vise(plage: str, version: tuple[int, ...]) -> bool:
    return _admet(plage.replace(" ", ""), version)


def main() -> int:
    try:
        avis = _get("https://api.github.com/advisories?ecosystem=pip&affects=starlette&per_page=100")
        st = _get("https://pypi.org/pypi/starlette/json")
        fa = _get("https://pypi.org/pypi/fastapi/json")
    except (urllib.error.URLError, TimeoutError) as e:
        print("source injoignable:", type(e).__name__)
        return 3

    plages = []
    for a in avis:
        for vul in a.get("vulnerabilities") or []:
            if vul["package"]["name"].lower() == "starlette":
                plages.append({"ghsa": a["ghsa_id"], "publie": a["published_at"][:10],
                               "plage": vul["vulnerable_version_range"],
                               "corrige": vul["first_patched_version"]})

    st_versions = sorted(v for v in (_v(x) for x in st["releases"]) if v)
    sures = [v for v in st_versions if not any(_vise(p["plage"], v) for p in plages)]
    starlette_retenue = sures[0]

    fa_versions = sorted(v for v in (_v(x) for x in fa["releases"]) if v and v >= (0, 115, 0))
    bornes = []
    premiere = None
    for v in fa_versions:
        info = _get(f"https://pypi.org/pypi/fastapi/{'.'.join(map(str, v))}/json")["info"]
        deps = [d for d in info.get("requires_dist") or [] if "extra" not in d]
        sp = next((d[len("starlette"):] for d in deps if d.lower().startswith("starlette")), "")
        pd = next((d[len("pydantic"):] for d in deps if d.lower().startswith("pydantic")), "")
        ok = _admet(sp, starlette_retenue) and _admet(pd, PYDANTIC_EPINGLE)
        bornes.append({"fastapi": ".".join(map(str, v)), "starlette": sp, "pydantic": pd,
                       "admet_le_couple": ok})
        if ok and premiere is None:
            premiere = v
    mineure = [v for v in fa_versions if v[:2] == premiere[:2]]
    fastapi_retenue = max(mineure)

    resultat = {
        "mesure_le": dt.date.today().isoformat(),
        "avis_starlette": plages,
        "starlette_retenue": ".".join(map(str, starlette_retenue)),
        "fastapi_premiere_compatible": ".".join(map(str, premiere)),
        "fastapi_retenue": ".".join(map(str, fastapi_retenue)),
        "bornes_fastapi": bornes,
    }
    SORTIE.write_text(json.dumps(resultat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("starlette", resultat["starlette_retenue"], "fastapi", resultat["fastapi_retenue"],
          "premiere", resultat["fastapi_premiere_compatible"], "avis", len(plages))
    return 0


if __name__ == "__main__":
    sys.exit(main())
