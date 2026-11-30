"""Lot 25-0 — un chiffre écrit se retrouve-t-il dans les corps reçus ?

Protocole et critères : `docs/phase0/verif-chiffres.md` (poussés avant la
première lecture). Lit les sessions `claude` du poste
(`~/.claude/projects/*/*.jsonl`) et écrit `docs/phase0/verif-chiffres.json` :
des COMPTES, et pour la strate A les seuls jetons (chiffre, unité, issue).
Aucun texte des strates B et C ne sort ; le détail lisible va dans
`mesures/verif-chiffres-detail.json` (gitignoré).

Usage : python -m scripts.measure_verif_chiffres [--base <dossier projects>]

Codes de sortie : 0 mesure écrite ; 3 aucune session lisible (rien d'écrit).
"""

from __future__ import annotations

import argparse
import bisect
import glob
import json
import re
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from scripts.report_dossier import TOOL_MARK, _text_of, saved_path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "phase0" / "verif-chiffres.json"
DETAIL = ROOT / "mesures" / "verif-chiffres-detail.json"
PILOT_DIR = "C--Users-daoud-dev-finterminal-pilote-depot"
ANALYSIS_DIR = "C--Users-daoud"

_MOIS = (
    "janvier|février|fevrier|mars|avril|mai|juin|juillet|août|aout|septembre|"
    "octobre|novembre|décembre|decembre|janv\\.?|févr\\.?|sept\\.?|oct\\.?|nov\\.?|déc\\.?"
)
# Masquées AVANT la lecture des nombres, et comptées : l'ordre compte (une
# date ISO contient une année, une référence `24-1b` ressemble à un signe).
EXCLUSIONS: list[tuple[str, re.Pattern[str]]] = [
    ("date_iso", re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?Z?)?")),
    # Une virgule APRÈS la date est la ponctuation de la phrase (« au 13/11, un
    # État… ») : trouvé à la relecture de la strate A, 25-0 §5.
    ("date_fr", re.compile(r"(?<![\d,.])\d{1,2}/\d{1,2}(?:/\d{2,4})?(?!\d|,\d)")),
    ("heure", re.compile(r"(?<![\d,.])\d{1,2}(?::\d{2}(?::\d{2})?|h\d{2}\b|h\b)")),
    ("jour_mois", re.compile(r"\b\d{1,2}(?:er|ᵉʳ)?\s+(?:" + _MOIS + r")(?:\s+\d{4})?", re.IGNORECASE)),
    ("reference", re.compile(
        r"(?:[a-z]*#\d+\b)"
        r"|(?:\b(?:lots?|PR|ticket|étape|feuille)\s+\d+(?:[-–]\d+)*[a-z]?\b)"
        r"|(?:\b[A-Z]{1,2}\d+(?:-\w+)*\b)"
        # Ni une fourchette : sans ces deux gardes, « 3,75-4 % » masquait « 75-4 »
        # et rendait « 3 » ; « 55-60 $ » disparaissait (25-1).
        r"|(?:(?<![\d,.])\b\d+-\d+[a-z]?(?:-\d+)*\b(?![,.]\d|[    ]?[%€$]))",
        re.IGNORECASE,
    )),
    ("ordinal", re.compile(r"\b\d+(?:ᵉʳ|ᵉ|er|ère|e|ème|eme)\b")),
]
_YEAR = re.compile(r"^(?:19|20)\d{2}$")

_UNITS = (
    r"%|pb|pts?|points?|x\b|×|k€|M€|Md€|Mds?\b|milliards?|millions?|"
    r"k\$|M\$|Md\$|k\b|M\b|€|\$|USD|EUR|DKK|GBP|CAD|CHF"
)
NUMBER = re.compile(
    r"(?<![\w.,])"
    r"(?P<sign>[−\-+])?"
    r"(?P<int>\d{1,3}(?:[    ]\d{3})+(?!\d)|\d+)"
    r"(?:(?P<sep>[,.])(?P<dec>\d+))?"
    r"(?!\d)"
    r"(?:[    ]?(?P<unit>" + _UNITS + r"))?"
    # Collé à un mot qui n'est pas une unité (`3D`, `v2`) : pas un chiffre.
    r"(?(unit)|(?!\w))"
)
MULTIPLIERS = {
    "k": Decimal(1000), "k€": Decimal(1000), "k$": Decimal(1000),
    "M": Decimal(10) ** 6, "M€": Decimal(10) ** 6, "M$": Decimal(10) ** 6,
    "million": Decimal(10) ** 6, "millions": Decimal(10) ** 6,
    "Md": Decimal(10) ** 9, "Mds": Decimal(10) ** 9, "Md€": Decimal(10) ** 9,
    "Md$": Decimal(10) ** 9, "milliard": Decimal(10) ** 9, "milliards": Decimal(10) ** 9,
}


def extract_numbers(text: str) -> tuple[list[dict[str, Any]], Counter]:
    """Les nombres d'un texte en français, et les exclusions comptées par catégorie."""
    excluded: Counter = Counter()
    masked = text
    for name, pattern in EXCLUSIONS:
        def _mask(m: re.Match[str], name: str = name) -> str:
            excluded[name] += 1
            return " " * len(m.group(0))
        masked = pattern.sub(_mask, masked)
    numbers = []
    for m in NUMBER.finditer(masked):
        unit = m.group("unit") or ""
        digits = re.sub(r"[    ]", "", m.group("int"))
        dec = m.group("dec") or ""
        if not unit and not dec and not m.group("sign") and _YEAR.match(digits):
            excluded["annee"] += 1
            continue
        try:
            value = Decimal(digits + ("." + dec if dec else ""))
        except InvalidOperation:
            continue
        if m.group("sign") in ("−", "-"):
            value = -value
        numbers.append({
            # Le masquage garde les longueurs : la position vaut dans le texte d'origine (25-1).
            "start": m.start(),
            "token": m.group(0).strip(),
            "value": value,
            "decimals": len(dec),
            "unit": unit,
            "decimal_point": m.group("sep") == ".",
            "sig_digits": len((digits + dec).lstrip("0")) or 1,
        })
    return numbers, excluded


def flatten(body: Any) -> tuple[list[float], list[float]]:
    """Feuilles numériques d'un corps (booléens exclus), et chaînes numériques à part."""
    nums: list[float] = []
    strings: list[float] = []
    stack = [body]
    while stack:
        node = stack.pop()
        if isinstance(node, bool) or node is None:
            continue
        if isinstance(node, (int, float)):
            nums.append(float(node))
        elif isinstance(node, str):
            s = node.strip()
            if s and len(s) < 40 and re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", s):
                strings.append(float(s))
        elif isinstance(node, dict):
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return nums, strings


class Source:
    """Les corps reçus avant un texte, triés pour la recherche par intervalle."""

    def __init__(self) -> None:
        self.raw: list[float] = []
        self.strings: list[float] = []
        self.n_bodies = 0

    def add(self, body: Any) -> None:
        nums, strings = flatten(body)
        self.raw.extend(nums)
        self.strings.extend(strings)
        self.n_bodies += 1

    def freeze(self) -> dict[str, list[float]]:
        return {
            "brut": sorted(self.raw),
            "pourcent": sorted(v * 100 for v in self.raw),
            "points_de_base": sorted(v * 10000 for v in self.raw),
            "chaine": sorted(self.strings),
            "signe": sorted({abs(v) for v in self.raw}
                            | {abs(v * 100) for v in self.raw}
                            | {abs(v) for v in self.strings}),
        }


def _hit(values: list[float], target: float, tol: float) -> bool:
    eps = tol + 1e-9 * max(1.0, abs(target))
    i = bisect.bisect_left(values, target - eps)
    return i < len(values) and values[i] <= target + eps


def recall(number: dict[str, Any], frozen: dict[str, list[float]], value: Decimal | None = None) -> str | None:
    """La première variante qui rapproche le chiffre d'une valeur du corps, ou None."""
    v = number["value"] if value is None else value
    mult = MULTIPLIERS.get(number["unit"], Decimal(1))
    target = float(v * mult)
    tol = float(Decimal("0.5") * Decimal(10) ** -number["decimals"] * mult)
    if _hit(frozen["brut"], target, tol):
        return "brut"
    if number["unit"] == "%" and _hit(frozen["pourcent"], target, tol):
        return "pourcent"
    if number["unit"] == "pb" and _hit(frozen["points_de_base"], target, tol):
        return "points_de_base"
    if _hit(frozen["chaine"], target, tol):
        return "chaine"
    if _hit(frozen["signe"], abs(target), tol):
        return "signe"
    return None


def perturbed(number: dict[str, Any], factor: str) -> Decimal | None:
    """Le chiffre faussé de ±10 % et réarrondi ; None s'il redonne le même."""
    q = Decimal(10) ** -number["decimals"]
    v = (number["value"] * Decimal(factor)).quantize(q)
    return None if v == number["value"] else v


def _sig_class(n: int) -> str:
    return str(n) if n < 4 else ">=4"


def _texts_of_event(ev: dict[str, Any]) -> list[tuple[str, str]]:
    """(origine, texte) : blocs de texte du modèle et fichiers qu'il écrit."""
    out = []
    content = (ev.get("message") or {}).get("content")
    if ev.get("type") != "assistant" or not isinstance(content, list):
        return out
    for c in content:
        if not isinstance(c, dict):
            continue
        if c.get("type") == "text" and c.get("text"):
            out.append(("texte", c["text"]))
        elif c.get("type") == "tool_use" and c.get("name") in ("Write", "Edit"):
            inp = c.get("input") or {}
            body = inp.get("content") or inp.get("new_string")
            if isinstance(body, str):
                out.append(("fichier", body))
    return out


def read_session(path: Path) -> list[tuple[str, str, dict[str, list[float]], int]]:
    """Chaque texte du modèle avec la source des corps reçus avant lui."""
    source = Source()
    frozen: dict[str, list[float]] | None = None
    pending: set[str] = set()
    items = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            content = (ev.get("message") or {}).get("content")
            if isinstance(content, list):
                for c in content:
                    if not isinstance(c, dict):
                        continue
                    if c.get("type") == "tool_use" and TOOL_MARK in c.get("name", ""):
                        pending.add(c.get("id"))
                    elif c.get("type") == "tool_result" and c.get("tool_use_id") in pending:
                        text = _text_of(c.get("content"))
                        if text is None:
                            continue
                        saved = saved_path(text)
                        if saved is not None:
                            if not Path(saved).exists():
                                continue
                            text = Path(saved).read_text(encoding="utf-8")
                        try:
                            source.add(json.loads(text))
                        except ValueError:
                            continue
                        frozen = None
            if source.n_bodies == 0:
                continue
            for origin, text in _texts_of_event(ev):
                if frozen is None:
                    frozen = source.freeze()
                items.append((origin, text, frozen, source.n_bodies))
    return items


def _exemple_lines(text: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip().startswith("Exemple :")]


def measure(base: Path) -> dict[str, Any]:
    strata: dict[str, dict[str, Any]] = {
        k: {"texts": 0, "sessions": set(), "numbers": 0, "decimal_point": 0,
            "excluded": Counter(), "recalled": Counter(), "not_recalled": 0,
            "by_sig": {}, "witness": {}}
        for k in ("A_exemple", "B_analyse", "C_pilote")
    }
    tokens_a: list[dict[str, Any]] = []
    detail: list[dict[str, Any]] = []
    seen_a: set[str] = set()
    for f in sorted(glob.glob(str(base / "*" / "*.jsonl"))):
        project = Path(f).parent.name
        if project not in (PILOT_DIR, ANALYSIS_DIR):
            continue
        try:
            items = read_session(Path(f))
        except OSError:
            continue
        for origin, text, frozen, n_bodies in items:
            targets: list[tuple[str, str]] = []
            if project == PILOT_DIR:
                if origin == "texte":
                    targets.append(("C_pilote", text))
                for ln in _exemple_lines(text):
                    if ln not in seen_a:
                        seen_a.add(ln)
                        targets.append(("A_exemple", ln))
            elif origin == "texte":
                targets.append(("B_analyse", text))
            for stratum, t in targets:
                st = strata[stratum]
                st["texts"] += 1
                st["sessions"].add(Path(f).stem)
                numbers, excluded = extract_numbers(t)
                st["excluded"].update(excluded)
                for n in numbers:
                    st["numbers"] += 1
                    st["decimal_point"] += n["decimal_point"]
                    variant = recall(n, frozen)
                    sig = _sig_class(n["sig_digits"])
                    by = st["by_sig"].setdefault(sig, {"numbers": 0, "recalled": 0})
                    by["numbers"] += 1
                    if variant:
                        st["recalled"][variant] += 1
                        by["recalled"] += 1
                    else:
                        st["not_recalled"] += 1
                    w = st["witness"].setdefault(sig, {"tested": 0, "not_applicable": 0, "false_recall": 0})
                    witness = []
                    for factor in ("1.1", "0.9"):
                        pv = perturbed(n, factor)
                        if pv is None:
                            w["not_applicable"] += 1
                            witness.append(None)
                            continue
                        w["tested"] += 1
                        hit = recall(n, frozen, pv)
                        w["false_recall"] += hit is not None
                        witness.append(hit)
                    if stratum == "A_exemple":
                        tokens_a.append({"token": n["token"], "unit": n["unit"],
                                         "sig_digits": n["sig_digits"], "recalled": variant,
                                         "witness_plus10": witness[0], "witness_minus10": witness[1]})
                        detail.append({"line": t, "token": n["token"], "recalled": variant,
                                       "session": Path(f).stem, "bodies_before": n_bodies})
    out: dict[str, Any] = {"strata": {}}
    for k, st in strata.items():
        considered = st["numbers"]
        recalled = sum(st["recalled"].values())
        out["strata"][k] = {
            "texts": st["texts"],
            "sessions": len(st["sessions"]),
            "numbers": considered,
            "decimal_point": st["decimal_point"],
            "excluded": dict(sorted(st["excluded"].items())),
            "recalled": recalled,
            "recalled_by_variant": dict(sorted(st["recalled"].items())),
            "not_recalled": st["not_recalled"],
            "recall_rate": round(recalled / considered, 4) if considered else None,
            "by_sig_digits": dict(sorted(st["by_sig"].items())),
            "witness_by_sig_digits": {
                s: {**w, "false_recall_rate": round(w["false_recall"] / w["tested"], 4) if w["tested"] else None}
                for s, w in sorted(st["witness"].items())
            },
        }
    out["A_tokens"] = tokens_a
    return {"summary": out, "detail": detail}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=str(Path.home() / ".claude" / "projects"))
    args = parser.parse_args(argv)
    res = measure(Path(args.base))
    if not any(s["texts"] for s in res["summary"]["strata"].values()):
        sys.stdout.write("aucune session lisible : rien d'ecrit\n")
        return 3
    OUT.write_text(json.dumps(res["summary"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    DETAIL.parent.mkdir(parents=True, exist_ok=True)
    DETAIL.write_text(json.dumps(res["detail"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for k, s in res["summary"]["strata"].items():
        sys.stdout.write(f"{k}: {s['texts']} textes, {s['numbers']} chiffres, rappel {s['recall_rate']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
