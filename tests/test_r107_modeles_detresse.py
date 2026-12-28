"""R107 : trois modèles de détresse de plus, et cinq qui n'y sont pas.

Mesuré le 2026-12-27.

| critère | résultat |
|---|---|
| C1 — calculables avec nos 37 concepts | **4 sur 8**, prédiction non réfutée |
| C2 — réplication sur jeu témoin | **3 sur 3** au dix-millième |
| C4 — couverture sur 1 026 émetteurs | Grover **70,5 %**, Zmijewski **64,2 %**, Springate **49,1 %** |

**C4 a réfuté ma prévision, et dans le bon sens** : je l'annonçais « basse, comme
le ROIC à 13,6 % ». Elle est de 3 à 7 fois supérieure, et la raison est
mesurable — aucun des trois ne lit les tags de dette courante, absents chez 57 %
des émetteurs, qui sont ce qui coule le ROIC (9,4 % sur le même échantillon).

**Fulmer (1984) est SUSPENDU** : ses neuf coefficients ne sont publiés par aucune
source consultée, et S5 interdit de servir un modèle non validé.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from app.services import quality_scores as qs
from app.services.quality_scores import (
    FULMER_SUSPENDED_REASON,
    GROVER_COEFFICIENTS,
    GROVER_INTERCEPT,
    GROVER_THRESHOLDS,
    SPRINGATE_COEFFICIENTS,
    SPRINGATE_THRESHOLD,
    ZMIJEWSKI_COEFFICIENTS,
    ZMIJEWSKI_INTERCEPT,
)

RACINE = Path(__file__).resolve().parent.parent


class _Temoin:
    """Un exercice dont chaque concept est posé explicitement."""

    def __init__(self, **concepts: float) -> None:
        self.vals = {k: Decimal(str(v)) for k, v in concepts.items()}
        self.issued_share_years = frozenset()
        self.diluted_count_confirmed = False

    def value(self, concept: str, year: int) -> Decimal | None:
        return self.vals.get(concept)

    def reconstructed_value(self, concept: str, year: int) -> Decimal | None:
        # D33 : aucun passif reconstruit dans ces exercices, tout est publié.
        return None


BASE = dict(assets=1000, assets_current=400, liabilities_current=200,
            operating_income=160, pretax_income=112, revenues=1200,
            net_income=100, liabilities=600)


def test_SPRINGATE_replique_le_cas_temoin_au_dix_millieme() -> None:
    """C2. A = 0,20 ; B = 0,16 ; C = 0,56 ; D = 1,20.

    S = 1,03(0,20) + 3,07(0,16) + 0,66(0,56) + 0,40(1,20)
      = 0,2060 + 0,4912 + 0,3696 + 0,4800 = **1,5468**

    Le résultat attendu est calculé à la main depuis la formule publiée, pas
    produit par le code puis comparé à lui-même.
    """
    assert qs.springate(_Temoin(**BASE), 2025, True)["value"] == 1.5468


def test_GROVER_replique_le_cas_temoin_CONSTANTE_COMPRISE() -> None:
    """C2. G = 1,650(0,20) + 3,404(0,16) − 0,016(0,10) + 0,057 = **0,930040**."""
    bloc = qs.grover(_Temoin(**BASE), 2025, True)
    assert abs(bloc["value"] - 0.930040) < 1e-9


def test_la_CONSTANTE_de_Grover_vaut_1_9_fois_la_zone_grise() -> None:
    """Mesuré, et j'avais d'abord écrit « près de trois fois » avant de poser le
    quotient. L'omettre ferait sortir de la zone grise un score en son milieu.
    """
    largeur = GROVER_THRESHOLDS[1] - GROVER_THRESHOLDS[0]
    assert largeur == 0.03
    assert round(float(GROVER_INTERCEPT) / largeur, 1) == 1.9


def test_ZMIJEWSKI_replique_LES_DEUX_SIGNES_du_terme_dispute() -> None:
    """C2. socle = −4,336 − 4,513(0,10) + 5,679(0,60) = **−1,3799**
    terme = 0,004 × 2,00 = 0,008 → X(+) = −1,3719, X(−) = −1,3879.
    """
    bloc = qs.zmijewski(_Temoin(**BASE), 2025, True)
    assert abs(bloc["value"] - (-1.3719)) < 1e-9
    assert abs(bloc["value_negative_sign"] - (-1.3879)) < 1e-9
    assert bloc["signs_agree"] is True
    assert bloc["position"] == "at_or_below_reference_threshold"


def test_quand_les_deux_SIGNES_ne_s_accordent_pas_la_POSITION_sort_a_null() -> None:
    """**C'est la garde qui rend le désaccord de sources visible plutôt que
    tranché par préférence.**

    Un actif courant très grand devant un passif courant minuscule rend le terme
    disputé assez gros pour franchir le seuil : X(+) et X(−) tombent de part et
    d'autre de zéro, à 3,80 et −3,80. Le SCORE reste servi — c'est un chiffre, et
    le lecteur doit voir de combien le désaccord le déplace — mais aucune
    position n'est affirmée.
    """
    bloc = qs.zmijewski(
        _Temoin(assets=1000, assets_current=950, liabilities_current=1,
                net_income=0, liabilities=764), 2025, True)
    assert bloc["value"] > 0 > bloc["value_negative_sign"]
    assert bloc["signs_agree"] is False
    assert bloc["position"] is None
    assert bloc["reason"] == "liquidity_sign_disputed"
    assert bloc["value"] is not None, "le score reste servi, seule la position tombe"


def test_le_signe_dispute_est_ANNONCE_meme_quand_les_deux_s_accordent() -> None:
    """Sinon le lecteur croirait le coefficient établi dès que le cas est facile."""
    bloc = qs.zmijewski(_Temoin(**BASE), 2025, True)
    assert bloc["liquidity_sign_disputed"] is True
    limites = qs.DEFINITIONS["zmijewski"]["known_limits"]
    assert "disputé" in limites and "null" in limites


def test_un_BILAN_NON_CLASSE_rend_les_trois_not_applicable() -> None:
    """C5. Banques et assureurs ne publient pas d'actif courant, et le critère
    est DANS LA DONNÉE, jamais dans un code SIC.
    """
    serie = _Temoin(assets=1000, net_income=100, liabilities=600, revenues=1200)
    for fonction in (qs.zmijewski, qs.springate, qs.grover):
        bloc = fonction(serie, 2025, False)
        assert bloc["status"] == "not_applicable"
        assert bloc["value"] is None and bloc["position"] is None


def test_un_TERME_MANQUANT_rend_null_et_JAMAIS_zero() -> None:
    """Un modèle qui compterait un terme manquant comme nul fabriquerait un
    jugement défavorable depuis un trou de données.
    """
    sans_ca = {k: v for k, v in BASE.items() if k != "revenues"}
    bloc = qs.springate(_Temoin(**sans_ca), 2025, True)
    assert bloc["value"] is None
    assert bloc["status"] == "missing_inputs"
    assert "revenues[2025]" in bloc["missing_inputs"]
    # Grover ne lit pas le chiffre d'affaires : il reste calculable.
    assert qs.grover(_Temoin(**sans_ca), 2025, True)["value"] is not None


def test_AUCUN_STATUT_NEUF_n_a_ete_introduit() -> None:
    """Six vocabulaires de statut dans un même payload seraient illisibles."""
    connus = {qs.COMPUTED, qs.MISSING_INPUTS, qs.UNDEFINED, qs.NOT_APPLICABLE}
    for fonction in (qs.zmijewski, qs.springate, qs.grover):
        for serie, classe in ((_Temoin(**BASE), True), (_Temoin(), True), (_Temoin(), False)):
            assert fonction(serie, 2025, classe)["status"] in connus


def test_FULMER_est_SUSPENDU_et_n_est_servi_NULLE_PART() -> None:
    """S5 : « aucun modèle servi sans validation ». Ses neuf coefficients ne sont
    publiés par aucune source consultée, et les écrire de mémoire dans un
    terminal financier serait une conclusion posée avant la mesure.
    """
    assert not hasattr(qs, "fulmer")
    assert "fulmer" not in qs.DEFINITIONS
    assert FULMER_SUSPENDED_REASON == "coefficients_not_replicated"


def test_les_CINQ_modeles_ecartes_sont_NOMMES_avec_leur_raison() -> None:
    """Un modèle hors de portée n'est pas approché par un substitut : il est
    écrit, avec ce qu'il faudrait.
    """
    doc = (RACINE / "docs" / "quality-scores.md").read_text(encoding="utf-8")
    for modele, manque in (
        ("CHS", "rendement en excès"),
        ("Shumway", "taille relative"),
        ("Taffler", "journalières"),
        ("Ohlson", "indice de prix du PNB"),
        ("Fulmer", "neuf coefficients"),
    ):
        assert f"**{modele}**" in doc, modele
        assert manque in doc, (modele, manque)


def test_les_COEFFICIENTS_sont_ceux_des_publications() -> None:
    """Un coefficient faux est la seule faute de ce lot qu'aucune mesure de
    couverture ne rattraperait.
    """
    assert ZMIJEWSKI_INTERCEPT == Decimal("-4.336")
    assert [ZMIJEWSKI_COEFFICIENTS[k] for k in ("roa", "leverage", "liquidity")] == [
        Decimal("-4.513"), Decimal("5.679"), Decimal("0.004")]
    assert [SPRINGATE_COEFFICIENTS[k] for k in "abcd"] == [
        Decimal("1.03"), Decimal("3.07"), Decimal("0.66"), Decimal("0.40")]
    assert SPRINGATE_THRESHOLD == 0.862
    assert [GROVER_COEFFICIENTS[k] for k in ("x1", "x3", "roa")] == [
        Decimal("1.650"), Decimal("3.404"), Decimal("-0.016")]
    assert GROVER_INTERCEPT == Decimal("0.057")
    assert GROVER_THRESHOLDS == (-0.02, 0.01)


def test_les_trois_PARTAGENT_leurs_termes_communs() -> None:
    """Les lire séparément ferait trois listes de `missing_inputs` qui
    divergeraient sur le même trou de données.
    """
    serie = _Temoin(assets=1000)
    manquants = [set(f(serie, 2025, True)["missing_inputs"])
                 for f in (qs.zmijewski, qs.springate, qs.grover)]
    communs = {"assets_current[2025]", "liabilities_current[2025]"}
    for m in manquants:
        assert communs <= m


def test_le_document_de_mesures_porte_la_REFUTATION_de_C4() -> None:
    texte = (
        RACINE / "docs" / "phase0" / "r107-modeles-detresse.md"
    ).read_text(encoding="utf-8")
    for attendu in (
        "| **Grover** (2001) | 723 | **70,5 %** |",  # la ligne, pas le chiffre seul
        "1 026",
        "9,4 %",  # le ROIC, le témoin qui explique l'écart
        "coefficients_not_replicated",
    ):
        assert attendu in texte, f"{attendu!r} absent du document de mesures"

    # **QUATRIÈME FOIS DE LA JOURNÉE QUE CE DÉFAUT REVIENT.** Chercher
    # « réfutée » n'importe où dans la page ne garde rien : la section C1 écrit
    # « la prédiction n'est PAS réfutée », donc le mot y est déjà et un titre de
    # C4 retourné passerait. Même défaut qu'à D258, D289, D290 et R101 : un test
    # qui balaie toute la page trouve le mot ailleurs. On vise le TITRE.
    assert "## C4 — MA PRÉVISION EST RÉFUTÉE, et dans le bon sens" in texte, (
        "le document doit DIRE que la prévision de couverture est tombée ; "
        "« n'est PAS réfutée », écrit en C1, ne compte pas"
    )


def test_le_CACHE_de_quality_a_bien_ete_BUMPE() -> None:
    """C5 l'annonçait, et **aucun test ne le vérifiait** — un défi l'a montré.

    Sans le bump, tout émetteur déjà chaud aurait servi un payload SANS les
    trois nouveaux blocs pendant les 24 h du TTL : le correctif ne se serait
    appliqué qu'aux entrées écrites après le déploiement, exactement le défaut
    que la PR #18 a payé en production et que la section Cache de `CLAUDE.md`
    documente depuis.
    """
    from app.services.quality import QUALITY_CACHE_VERSION

    assert QUALITY_CACHE_VERSION == "v14"
    source = (RACINE / "app" / "services" / "quality.py").read_text(encoding="utf-8")
    assert "v14 (R107)" in source, "le bump doit porter la raison qui l'a causé"
