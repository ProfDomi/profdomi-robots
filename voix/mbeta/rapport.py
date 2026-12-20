"""Compte rendu en français, affiché dans le résumé de l'exécution GitHub."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from .budget import MSG_BUDGET

# Ordre n° 36 : un professeur sans voix propre lit avec la voix de M. Beta (repris dans selection.py).
MSG_VOIX_SECOURS = "professeurs sans voix propre : voix de M. Beta utilisée"


def icone_absent(ligne: str) -> str:
    """🔈 voix de M. Beta utilisée en attendant ; 🔇 professeur ou leçons sautés."""
    return "🔈" if ligne.startswith(MSG_VOIX_SECOURS) else "🔇"


def duree_lisible(secondes: float) -> str:
    s = int(round(secondes))
    h, reste = divmod(s, 3600)
    m, s = divmod(reste, 60)
    if h:
        return f"{h} h {m:02d} min"
    if m:
        return f"{m} min {s:02d} s"
    return f"{s} s"


@dataclass
class Bilan:
    a_faire: int = 0
    generes: int = 0
    reutilises: int = 0
    reprises: int = 0  # éléments dont une fin de phrase a été refaite
    douteux: list[str] = field(default_factory=list)  # éléments à écouter
    par_genre: dict[str, int] = field(default_factory=dict)  # sons faits (fabriqués ou réutilisés) par type

    def compter(self, genre: str) -> None:
        self.par_genre[genre] = self.par_genre.get(genre, 0) + 1
    erreurs: list[str] = field(default_factory=list)
    sans_voix: list[str] = field(default_factory=list)  # « Mme Zêta : pas encore de voix »
    calcul_s: float = 0.0  # temps passé à fabriquer les sons
    son_s: float = 0.0  # durée totale des sons obtenus
    total_s: float = 0.0  # durée totale de l'exécution
    chargement_s: float = 0.0
    arret_temps: bool = False
    # Ordre n° 47 : l'écoute (faster-whisper) et les sons signalés.
    ecoute_modele: str = ""
    ecoute_chargement_s: float = 0.0
    ecoute_s: float = 0.0  # temps passé à écouter (tous essais compris)
    ecoutes: int = 0  # sons fabriqués et écoutés
    signales_refaits: int = 0
    budget_atteint: bool = False  # ordre n° 55 : 85 % des minutes GitHub du mois
    # Ordre n° 94 : bruits coupés sans refaire, longs textes découpés, essais, progression gardée au fil de l'eau.
    bruits_coupes: int = 0
    textes_decoupes: int = 0
    essais: int = 0
    a_ecouter: int = 0  # éléments gardés après 3 essais (version la moins bruitée)
    progression_echecs: int = 0  # copies de la progression refusées par le stockage

    @property
    def restants(self) -> int:
        return max(0, self.a_faire - self.generes - self.reutilises - len(self.erreurs))

    @property
    def vitesse(self) -> float | None:
        """Secondes de calcul par seconde de son."""
        return self.calcul_s / self.son_s if self.son_s > 0 else None

    def texte(self, titre: str = "Voix des professeurs virtuels — compte rendu") -> str:
        lignes = [f"## {titre}", ""]
        lignes.append(f"- Éléments à générer au départ : **{self.a_faire}**")
        lignes.append(f"- Sons générés : **{self.generes}**")
        lignes.append(f"- Sons réutilisés sans calcul : **{self.reutilises}**")
        lignes.append(f"- Fins de phrases reprises : **{self.reprises}**")
        if self.par_genre:
            noms = {"mbeta": "phrases des professeurs", "fiche": "fiche", "partie": "titres de parties", "phrase": "phrases", "exemple": "exemples", "exercice": "exercices", "figure": "images", "etape": "étapes de tracés", "texte": "textes d’étude"}
            detail = ", ".join(f"{noms.get(g, g)} {self.par_genre.get(g, 0)}" for g in noms)
            lignes.append(f"- Sons prêts par type : {detail}")
        lignes.append(f"- En erreur : **{len(self.erreurs)}**")
        lignes.append(f"- Restants (pour la prochaine exécution) : **{self.restants}**")
        lignes.append(f"- Durée totale : **{duree_lisible(self.total_s)}** (dont chargement du modèle : {duree_lisible(self.chargement_s)})")
        if self.vitesse is not None:
            lignes.append(
                f"- Vitesse mesurée : **{self.vitesse:.1f} secondes de calcul par seconde de son** "
                f"({duree_lisible(self.son_s)} de son en {duree_lisible(self.calcul_s)} de calcul)"
            )
        if self.ecoute_modele:
            par_son = self.ecoute_s / self.ecoutes if self.ecoutes else 0.0
            lignes.append(
                f"- Écoute (faster-whisper « {self.ecoute_modele} », processeur, int8) : **{par_son:.1f} s par son** en moyenne "
                f"({duree_lisible(self.ecoute_s)} au total ; chargement : {duree_lisible(self.ecoute_chargement_s)})"
            )
        lignes.append(f"- Sons signalés refaits : **{self.signales_refaits}**")
        if self.generes:
            lignes.append(f"- Bruits coupés entre deux mots, sans refaire le son : **{self.bruits_coupes}**")
            lignes.append(f"- Longs textes fabriqués phrase par phrase : **{self.textes_decoupes}** ; synthèses faites : **{self.essais}**")
            if self.a_ecouter:
                lignes.append(f"- 🎧 Gardés après 3 essais (version la moins bruitée), à écouter : **{self.a_ecouter}**")
        if self.progression_echecs:
            lignes.append(f"- ⚠️ Copie de la progression dans le stockage refusée **{self.progression_echecs}** fois : seule la copie locale est gardée.")
        lignes.append(f"- Minutes GitHub consommées (estimation) : **environ {max(1, round(self.total_s / 60) + 1)} min**")
        secours = [a for a in self.sans_voix if a.startswith(MSG_VOIX_SECOURS)]
        sautes = [a for a in self.sans_voix if not a.startswith(MSG_VOIX_SECOURS)]
        if secours:
            lignes += ["", "### Voix de secours", ""] + [f"- {icone_absent(a)} {a}" for a in secours]
        if sautes:
            lignes += ["", "### Professeurs sautés", ""] + [f"- {icone_absent(a)} {a}" for a in sautes]
        if self.budget_atteint:
            lignes += ["", f"⏸️ {MSG_BUDGET}"]
        elif self.arret_temps:
            lignes += ["", "⏱️ Arrêt volontaire avant la limite de temps (45 minutes au plus par passage) : le reste sera fait à la prochaine exécution."]
        if self.douteux:
            lignes += ["", "### Éléments douteux, à écouter (fin coupée, durée ou écoute qui ne retrouve pas le texte)", ""]
            lignes += [f"- {d}" for d in self.douteux[:100]]
            lignes += ["", "Pour refaire l'un d'eux : « Run workflow », champ « refaire », en collant son identifiant."]
        if self.erreurs:
            lignes += ["", "### Erreurs", ""] + [f"- {e}" for e in self.erreurs[:50]]
            if len(self.erreurs) > 50:
                lignes.append(f"- … et {len(self.erreurs) - 50} autres")
        return "\n".join(lignes) + "\n"


def publier(texte: str) -> None:
    """Écrit dans le résumé de l'exécution GitHub (et à l'écran)."""
    print(texte)
    chemin = os.environ.get("GITHUB_STEP_SUMMARY")
    if chemin:
        with open(chemin, "a", encoding="utf-8") as f:
            f.write(texte + "\n")


def noter_sons(n: int) -> None:
    """Ordre n° 50 : le nombre de sons traités, lu par la dernière étape du robot (job_run_log)."""
    chemin = os.environ.get("VOIX_PASSAGE")
    if chemin:
        import json

        with open(chemin, "w", encoding="utf-8") as f:
            json.dump({"sons": int(n)}, f)


def sortie_github(cle: str, valeur: str) -> None:
    chemin = os.environ.get("GITHUB_OUTPUT")
    if chemin:
        with open(chemin, "a", encoding="utf-8") as f:
            f.write(f"{cle}={valeur}\n")
