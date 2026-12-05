"""Ordre n° 48 — les formules en français parlé (ce que dit le professeur).

MÊMES RÈGLES que le site ProfDomi ; le fichier de cas voix/tests/parle-cas.json (le même que celui du site) est vérifié par
pytest et par Vitest. Toute règle ajoutée ici doit l'être là-bas, dans le même ordre.

Repérage des formules (même règle que le site) :
  « $...$ » dans la phrase, « $$...$$ » seule sur sa ligne ; « $ » suivi d'une espace, ou « \\$ », reste un dollar ;
  « $ » fermant : pas d'espace juste avant, pas de chiffre juste après, pas de retour à la ligne dedans.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# ---------------------------------------------------------------- Repérage des formules


@dataclass(frozen=True)
class Formule:
    tex: str
    seule: bool  # « $$…$$ » : seule sur sa ligne
    brut: str


def _echappe(s: str, i: int) -> bool:
    n, j = 0, i - 1
    while j >= 0 and s[j] == "\\":
        n += 1
        j -= 1
    return n % 2 == 1


def formule_a(s: str, i: int) -> tuple[str, bool, int] | None:
    """Formule qui commence à `i` (un « $ » non échappé) : (code, seule, fin), ou None."""
    if i >= len(s) or s[i] != "$" or _echappe(s, i):
        return None
    if s[i + 1 : i + 2] == "$":
        j = i + 2
        while True:
            j = s.find("$$", j)
            if j == -1:
                return None
            if not _echappe(s, j):
                tex = s[i + 2 : j]
                return (tex.strip(), True, j + 2) if tex.strip() else None
            j += 1
    premier = s[i + 1 : i + 2]
    if not premier or premier.isspace() or premier == "$":
        return None
    for j in range(i + 1, len(s)):
        c = s[j]
        if c == "\n":
            return None
        if c != "$" or _echappe(s, j):
            continue
        if s[j - 1].isspace() or (j + 1 < len(s) and s[j + 1] in "0123456789"):
            continue
        return s[i + 1 : j], False, j + 1
    return None


def decouper(s: str) -> list[str | Formule]:
    """Le texte en morceaux : du texte (str) et des formules."""
    out: list[str | Formule] = []
    buf, i = "", 0
    while i < len(s):
        m = formule_a(s, i) if s[i] == "$" else None
        if m:
            if buf:
                out.append(buf)
            buf = ""
            out.append(Formule(m[0], m[1], s[i : m[2]]))
            i = m[2]
        else:
            buf += s[i]
            i += 1
    if buf:
        out.append(buf)
    return out


def a_formule(s: str | None) -> bool:
    s = s or ""
    i = s.find("$")
    while i != -1:
        if formule_a(s, i):
            return True
        i = s.find("$", i + 1)
    return False


# ---------------------------------------------------------------- Vocabulaire

SYMBOLES = {
    "times": "fois", "cdot": "fois", "div": "divisé par", "pm": "plus ou moins", "mp": "moins ou plus",
    "neq": "différent de", "ne": "différent de", "leq": "inférieur ou égal à", "le": "inférieur ou égal à", "leqslant": "inférieur ou égal à",
    "geq": "supérieur ou égal à", "ge": "supérieur ou égal à", "geqslant": "supérieur ou égal à", "approx": "environ égal à", "simeq": "environ égal à",
    "equiv": "équivaut à", "to": "tend vers", "rightarrow": "tend vers", "longrightarrow": "tend vers", "mapsto": "a pour image",
    "Rightarrow": "implique", "implies": "implique", "Leftrightarrow": "équivaut à", "iff": "équivaut à",
    "in": "appartient à", "notin": "n'appartient pas à", "subset": "est inclus dans", "subseteq": "est inclus dans", "cup": "union", "cap": "inter",
    "emptyset": "l'ensemble vide", "varnothing": "l'ensemble vide", "forall": "pour tout", "exists": "il existe", "infty": "l'infini",
    "parallel": "parallèle à", "perp": "perpendiculaire à", "angle": "angle", "degree": "degrés", "circ": "rond", "prime": "prime",
    "cdots": "et ainsi de suite", "ldots": "et ainsi de suite", "dots": "et ainsi de suite", "%": "pour cent",
    "pi": "pi", "alpha": "alpha", "beta": "bêta", "gamma": "gamma", "Gamma": "gamma", "delta": "delta", "Delta": "delta", "epsilon": "epsilon", "varepsilon": "epsilon",
    "theta": "thêta", "lambda": "lambda", "mu": "mu", "nu": "nu", "rho": "rhô", "sigma": "sigma", "Sigma": "sigma", "tau": "tau", "phi": "phi", "varphi": "phi",
    "omega": "oméga", "Omega": "oméga", "Pi": "pi",
}
FONCTIONS = {"sin": "sinus", "cos": "cosinus", "tan": "tangente", "ln": "logarithme népérien", "log": "logarithme", "exp": "exponentielle"}
OPERATEURS = {"+": "plus", "-": "moins", "=": "égale", "<": "inférieur à", ">": "supérieur à", "/": "sur", "*": "fois", "!": "factorielle", ",": ",", ";": ",", ":": ":"}
RELATIONS = frozenset({
    "times", "cdot", "div", "pm", "mp", "neq", "ne", "leq", "le", "leqslant", "geq", "ge", "geqslant", "approx", "simeq", "equiv", "to", "rightarrow",
    "longrightarrow", "mapsto", "Rightarrow", "implies", "Leftrightarrow", "iff", "in", "notin", "subset", "subseteq", "cup", "cap", "parallel", "perp", "\\", "end",
})
SILENCE = frozenset({",", ";", "!", ":", " ", "quad", "qquad", "left", "right", "big", "Big", "bigg", "Bigg", "displaystyle", "{", "}", "limits"})
TEXTE_BRUT = frozenset({"text", "textrm", "mathrm", "mathbb", "mathbf", "mathit", "mathcal", "operatorname", "boldsymbol", "overline", "bar"})
LETTRES_FONCTIONS = frozenset("fghuv")
RACINES = {"2": "carrée", "3": "cubique", "4": "quatrième", "5": "cinquième", "6": "sixième", "7": "septième", "8": "huitième", "9": "neuvième", "10": "dixième"}
NOMBRES = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf", "vingt"]


def _nombre(d: str) -> str:
    n = int(d)
    return NOMBRES[n] if n < len(NOMBRES) else d


# ---------------------------------------------------------------- Découpage

@dataclass(frozen=True)
class Tok:
    t: str  # cmd, num, let, ch
    v: str


_NUM = re.compile(r"[0-9]+(?:[.,][0-9]+)*")
_CMD = re.compile(r"[A-Za-z]+")


def _jetons(tex: str) -> list[Tok]:
    s = tex.replace("{,}", ",")
    out: list[Tok] = []
    i = 0
    while i < len(s):
        c = s[i]
        if c.isspace():
            i += 1
            continue
        if c == "\\":
            m = _CMD.match(s, i + 1)
            if m:
                out.append(Tok("cmd", m.group()))
                i = m.end()
            else:
                out.append(Tok("cmd", s[i + 1 : i + 2]))
                i += 2
            continue
        m = _NUM.match(s, i)
        if m:
            out.append(Tok("num", m.group()))
            i = m.end()
            continue
        out.append(Tok("let" if c.isalpha() else "ch", c))
        i += 1
    return out


def _maj(c: str) -> bool:
    return "A" <= c <= "Z"


# ---------------------------------------------------------------- Lecture

class _Lecteur:
    def __init__(self, tk: list[Tok]) -> None:
        self.tk, self.i = tk, 0

    def peek(self, k: int = 0) -> Tok | None:
        j = self.i + k
        return self.tk[j] if 0 <= j < len(self.tk) else None

    def next(self) -> Tok | None:
        t = self.peek()
        self.i += 1
        return t

    def est(self, v: str, k: int = 0) -> bool:
        t = self.peek(k)
        return t is not None and t.v == v and t.t in ("ch", "cmd")

    def suite(self) -> list[str]:
        w: list[str] = []
        while self.peek() is not None:
            w.extend(self.element(w))
        return w

    def brut(self) -> list[Tok]:
        t = self.next()
        if t is None:
            return []
        if not (t.t == "ch" and t.v == "{"):
            return [t]
        out: list[Tok] = []
        profondeur = 1
        u = self.next()
        while u is not None:
            if u.t == "ch" and u.v == "{":
                profondeur += 1
            if u.t == "ch" and u.v == "}":
                profondeur -= 1
                if profondeur == 0:
                    break
            out.append(u)
            u = self.next()
        return out

    def argument(self) -> list[str]:
        if self.est("{"):
            return _Lecteur(self.brut()).suite()
        if self.peek() is None:
            return []
        return self.atome([])

    def de(self) -> list[str]:
        t = self.peek()
        if t is None:
            return []
        if t.t == "ch" and (t.v in OPERATEURS or t.v in ("}", "&")):
            return []
        if t.t == "cmd" and t.v in RELATIONS:
            return []
        return ["de"]

    def bornes(self) -> tuple[list[str] | None, list[str] | None]:
        bas: list[str] | None = None
        haut: list[str] | None = None
        for _ in range(2):
            if self.est("_") and bas is None:
                self.next()
                bas = self.argument()
            elif self.est("^") and haut is None:
                self.next()
                haut = self.argument()
        return bas, haut

    def element(self, avant: list[str]) -> list[str]:
        w = self.atome(avant)
        while True:
            if self.est("^"):
                self.next()
                w.extend(_puissance(self.brut_ou_groupe()))
            elif self.est("_"):
                self.next()
                w.extend(["indice", *self.argument()])
            elif self.est("'"):
                self.next()
                w.append("prime")
            else:
                break
        return w

    def brut_ou_groupe(self) -> list[Tok]:
        if self.est("{"):
            return self.brut()
        t = self.next()
        return [t] if t is not None else []

    def parentheses(self) -> list[str]:
        profondeur, dedans = 1, []
        u = self.next()
        while u is not None:
            if u.t == "ch" and u.v == "(":
                profondeur += 1
            if u.t == "ch" and u.v == ")":
                profondeur -= 1
                if profondeur == 0:
                    break
            dedans.append(u)
            u = self.next()
        return _Lecteur(dedans).suite()

    def intervalle(self, ouvrant: str) -> list[str] | None:
        profondeur, pv, k = 0, -1, 0
        while self.peek(k) is not None:
            t = self.peek(k)
            if t.t == "ch" and t.v in ("{", "("):
                profondeur += 1
            if t.t == "ch" and t.v in ("}", ")"):
                profondeur -= 1
            if profondeur < 0:
                return None
            if profondeur:
                k += 1
                continue
            if t.t == "ch" and t.v == ";" and pv < 0:
                pv = k
            elif t.t == "ch" and t.v in ("]", "[") and pv > 0:
                a = _Lecteur(self.tk[self.i : self.i + pv]).suite()
                b = _Lecteur(self.tk[self.i + pv + 1 : self.i + k]).suite()
                self.i += k + 1
                g, d = ouvrant == "[", t.v == "]"
                if g and d:
                    return ["intervalle fermé", *a, *b]
                if not g and not d:
                    return ["intervalle ouvert", *a, *b]
                return ["intervalle de", *a, "à", *b, ",", "fermé en" if g else "ouvert en", *a, "et", "fermé en" if d else "ouvert en", *b]
            k += 1
        return None

    def atome(self, avant: list[str]) -> list[str]:
        t = self.next()
        if t.t == "num":
            return [t.v]
        if t.t == "let":
            if _maj(t.v):
                v = t.v
                while self.peek() is not None and self.peek().t == "let" and _maj(self.peek().v):
                    v += self.next().v
                return [v]
            if t.v in LETTRES_FONCTIONS:
                primes = []
                while self.est("'"):
                    self.next()
                    primes.append("prime")
                if self.est("("):
                    self.next()
                    return [t.v, *primes, "de", *self.parentheses()]
                return [t.v, *primes]
            return [t.v]
        if t.t == "ch":
            if t.v == "{":
                self.i -= 1
                return _Lecteur(self.brut()).suite()
            if t.v == "|":
                reste = self.tk[self.i :]
                k = next((n for n, u in enumerate(reste) if u.v == "|" and u.t == "ch"), -1)
                if k < 0:
                    return []
                dedans = _Lecteur(self.tk[self.i : self.i + k]).suite()
                self.i += k + 1
                return ["valeur absolue de", *dedans]
            if t.v in ("[", "]"):
                return self.intervalle(t.v) or []
            if t.v == "(":
                dedans = self.parentheses()
                return [*dedans, "le tout"] if self.est("^") and len(dedans) > 1 else dedans
            if t.v in (")", "&", "}"):
                return []
            return [OPERATEURS[t.v]] if t.v in OPERATEURS else [t.v]
        v = t.v
        if v in ("frac", "dfrac", "tfrac"):
            a, b = self.argument(), self.argument()
            return [*a, "sur", *b] if len(a) == 1 and len(b) == 1 else ["la fraction de numérateur", *a, "et de dénominateur", *b]
        if v == "sqrt":
            n: list[Tok] | None = None
            if self.est("["):
                self.next()
                n = []
                u = self.next()
                while u is not None and not (u.t == "ch" and u.v == "]"):
                    n.append(u)
                    u = self.next()
            x = self.argument()
            idx = "".join(u.v for u in n) if n is not None else ""
            nom = "carrée" if n is None else RACINES.get(idx, f"{idx}-ième")
            return [f"racine {nom} de", *x]
        if v in ("vec", "overrightarrow"):
            return ["vecteur", *self.argument()]
        if v in ("widehat", "hat"):
            return ["angle", *self.argument()]
        if v in TEXTE_BRUT:
            brut = "".join(SYMBOLES.get(u.v, u.v) if u.t == "cmd" else u.v for u in self.brut()).strip()
            return [brut] if brut else []
        if v == "lim":
            bas, _ = self.bornes()
            return [*(["limite quand", *bas] if bas is not None else ["limite"]), *self.de()]
        if v in ("int", "sum", "prod"):
            bas, haut = self.bornes()
            nom = {"int": "intégrale", "sum": "somme", "prod": "produit"}[v]
            lien = "de" if v == "int" else "pour"
            b = [lien, *bas, "à", *haut] if bas is not None and haut is not None else [lien, *bas] if bas is not None else []
            return [nom, *b, *self.de()]
        if v in FONCTIONS:
            w = [FONCTIONS[v]]
            if self.est("^"):
                self.next()
                w.extend(_puissance(self.brut_ou_groupe()))
            w.append("de")
            if self.est("("):
                self.next()
                w.extend(self.parentheses())
            return w
        if v in ("lvert", "rvert", "vert"):
            self.i -= 1
            self.tk[self.i] = Tok("ch", "|")
            return self.atome(avant)
        if v == "begin":
            env = "".join(u.v for u in self.brut())
            lignes: list[list[str]] = [[]]
            u = self.peek()
            while u is not None and not (u.t == "cmd" and u.v == "end"):
                if u.t == "cmd" and u.v == "\\":
                    self.next()
                    lignes.append([])
                else:
                    lignes[-1].extend(self.element(lignes[-1]))
                u = self.peek()
            if self.est("end"):
                self.next()
                self.brut()
            ls = [l for l in lignes if l]
            if env == "cases":
                out = ["le système"]
                for k, l in enumerate(ls):
                    out.extend(["et", *l] if k else l)
                return out
            out = []
            for k, l in enumerate(ls):
                out.extend([",", *l] if k else l)
            return out
        if v == "\\":
            return [","]
        if v in SILENCE:
            return []
        if v in SYMBOLES:
            return [SYMBOLES[v]]
        return [v]


def _puissance(exp: list[Tok]) -> list[str]:
    if len(exp) == 1:
        e = exp[0]
        if e.t == "cmd" and e.v in ("circ", "degree"):
            return ["degrés"]
        if e.t == "cmd" and e.v == "prime":
            return ["prime"]
        if e.t == "num" and e.v == "2":
            return ["au carré"]
        if e.t == "num" and e.v == "3":
            return ["au cube"]
    return ["puissance", *_Lecteur(list(exp)).suite()]


def _propre(mots: list[str]) -> str:
    t = re.sub(r"\s+", " ", " ".join(mots))
    t = re.sub(r"\s+([,:])", r"\1", t)
    t = re.sub(r",(\s*,)+", ",", t)
    t = re.sub(r"^[\s,]+|[\s,]+$", "", t)
    return t.strip()


_CE = re.compile(r"\\ce\s*\{")


def parler_formule(tex: str) -> str:
    """Une formule (code LaTeX, sans les « $ ») en français parlé. La chimie (\\ce{…}) est lue à part."""
    w: list[str] = []
    reste = tex
    m = _CE.search(reste)
    while m:
        profondeur, j = 1, m.end()
        while j < len(reste) and profondeur:
            if reste[j] == "{":
                profondeur += 1
            elif reste[j] == "}":
                profondeur -= 1
            j += 1
        w.extend(_Lecteur(_jetons(reste[: m.start()])).suite())
        w.append(parler_chimie(reste[m.end() : j if profondeur else j - 1]))
        reste = reste[j:]
        m = _CE.search(reste)
    w.extend(_Lecteur(_jetons(reste)).suite())
    return _propre(w)


# ---------------------------------------------------------------- Chimie (\ce{…}, extension mhchem)

ETATS = {"aq": "aqueux", "s": "solide", "l": "liquide", "g": "gazeux"}
_ETAT = re.compile(r"\((aq|s|l|g)\)")
_CHARGE = re.compile(r"\^\{?([0-9]*)([+-])\}?")
_CHIFFRES = re.compile(r"[0-9]+")
_SYMBOLE = re.compile(r"[A-Z][a-z]?")
_COEF = re.compile(r"([0-9]+)(?:/([0-9]+))?")


def _espece(s: str) -> list[str]:
    w: list[str] = []
    i = 0
    m = _COEF.match(s)
    if m:
        w.append(f"{m.group(1)} sur {m.group(2)}" if m.group(2) else m.group(1))
        i = m.end()
    while i < len(s):
        r = s[i:]
        if m := _ETAT.match(r):
            w.append(ETATS[m.group(1)])
            i += m.end()
        elif m := _CHARGE.match(r):
            if m.group(1):
                w.append(_nombre(m.group(1)))
            w.append("plus" if m.group(2) == "+" else "moins")
            i += m.end()
        elif r in ("+", "-"):
            w.append("plus" if r == "+" else "moins")
            i += 1
        elif m := _CHIFFRES.match(r):
            w.append(_nombre(m.group()))
            i += m.end()
        elif m := _SYMBOLE.match(r):
            w.append(" ".join(m.group()))
            i += m.end()
        elif r[0] in ".·*":
            w.append("point")
            i += 1
        else:
            if r[0].isalpha():
                w.append(r[0])
            i += 1
    return w


def parler_chimie(src: str) -> str:
    """Une équation chimique (contenu de \\ce{…}) en français parlé."""
    w: list[str] = []
    for part in src.strip().split():
        if part in ("->", "→", "="):
            w.append("donne")
        elif part in ("<=>", "<->", "⇌"):
            w.append("équilibre")
        elif part == "+":
            w.append("plus")
        elif _ETAT.fullmatch(part):
            w.append(ETATS[part[1:-1]])
        else:
            w.extend(_espece(part))
    return _propre(w)


# ---------------------------------------------------------------- Texte complet

def parler_texte(texte: str | None) -> str:
    """Le texte avec ses formules dites en français. Un texte sans formule est rendu tel quel."""
    texte = texte or ""
    parts = decouper(texte)
    if not any(isinstance(p, Formule) for p in parts):
        return texte
    out = "".join((f" {parler_formule(p.tex)} " if p.seule else parler_formule(p.tex)) if isinstance(p, Formule) else p for p in parts)
    return re.sub(r" {2,}", " ", out).strip()
