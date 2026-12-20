"""D226-2 : combien de déposants ne sont lus que par NetIncomeLossAvailableToCommonStockholdersBasic ?

Lit le bulk `companyfacts.zip` de la SEC déjà téléchargé (chemin en argument),
sans réseau. Pour chaque déposant : dernière clôture annuelle (10-K, durée de
350 à 380 jours) de NetIncomeLoss / ProfitLoss, et de la balise de repli.
Sont comptés : ceux où la balise de repli va plus loin que la lecture actuelle
(absente ou en retard d'au moins un an), avec ou sans dividendes préférentiels
déclarés la même année.

Sortie : docs/phase0/resultat-net-repli.json (rejouable).
"""
import json
import sys
import zipfile
from datetime import date
from pathlib import Path

PRIMARY = ("NetIncomeLoss", "ProfitLoss")
FALLBACK = "NetIncomeLossAvailableToCommonStockholdersBasic"
PREF = ("PreferredStockDividendsIncomeStatementImpact",
        "PreferredStockDividendsAndOtherAdjustments",
        "DividendsPreferredStock", "DividendsPreferredStockCash")


def annual_ends(facts: dict, tag: str) -> dict[str, float]:
    """clôture annuelle -> valeur, pour les dépôts 10-K en durée d'un an."""
    out: dict[str, float] = {}
    node = facts.get(tag)
    if not node:
        return out
    for unit in node.get("units", {}).values():
        for f in unit:
            if not f.get("form", "").startswith("10-K") or "start" not in f:
                continue
            d0, d1 = date.fromisoformat(f["start"]), date.fromisoformat(f["end"])
            if 350 <= (d1 - d0).days <= 380:
                out[f["end"]] = f["val"]
    return out


def main(zip_path: str) -> int:
    rows = []
    n = 0
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            if not name.endswith(".json"):
                continue
            n += 1
            doc = json.loads(z.read(name))
            facts = doc.get("facts", {}).get("us-gaap", {})
            if FALLBACK not in facts:
                continue
            alt = annual_ends(facts, FALLBACK)
            if not alt:
                continue
            prim: dict[str, float] = {}
            for tag in PRIMARY:
                prim.update(annual_ends(facts, tag))
            last_alt = max(alt)
            last_prim = max(prim) if prim else None
            if last_prim is not None and (
                    date.fromisoformat(last_alt) - date.fromisoformat(last_prim)).days < 365:
                continue
            pref = any(annual_ends(facts, t).get(last_alt) for t in PREF)
            rows.append({
                "cik": doc.get("cik"), "nom": doc.get("entityName"),
                "derniere_cloture_repli": last_alt,
                "derniere_cloture_actuelle": last_prim,
                "dividendes_preferentiels_cette_annee": pref,
            })
    vivants = [r for r in rows if r["derniere_cloture_repli"] >= "2025-06-01"]
    out = {
        "source": Path(zip_path).name, "fichiers_lus": n,
        "repli_plus_loin_que_la_lecture_actuelle": len(rows),
        "dont_clotures_depuis_2025-06": len(vivants),
        "dont_vivants_avec_dividendes_preferentiels": sum(
            r["dividendes_preferentiels_cette_annee"] for r in vivants),
        "vivants": vivants,
    }
    Path("docs/phase0/resultat-net-repli.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.stdout.write(json.dumps({k: v for k, v in out.items() if k != "vivants"}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
