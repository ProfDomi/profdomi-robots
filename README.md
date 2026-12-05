# ProfDomi — robots

Ce dépôt contient **seulement le code des robots** de ProfDomi, qui tournent sur GitHub Actions :

- **Voix** (`voix/`) : fabrique les sons des leçons avec la voix de chaque professeur virtuel (phrases, exemples,
  images, étapes des tracés), puis les réécoute pour vérifier qu'ils disent bien le texte. Le mode « contrôle »
  réécoute les sons déjà fabriqués.
- **Vidéos** (`video/`) : fabrique la vidéo d'une leçon (une image par étape et le son de l'étape) quand un enseignant
  la demande.
- **Entretien** (`voix/suivi.py`) : alertes de consommation, nettoyage des fichiers des comptes supprimés et signe
  de vie de la base.

## Aucun secret ici

- Aucune clé, aucun mot de passe, aucune adresse et aucune donnée d'élève ou de parent n'est dans ce dépôt.
- Les deux secrets (`SUPABASE_URL` et `SUPABASE_SERVICE_ROLE_KEY`) sont rangés dans les **secrets du dépôt** sur
  GitHub. Les flux les masquent dans les journaux.
- Jamais d'enregistrement de voix, de son, de vidéo ni de modèle dans Git (voir `.gitignore`).
- Les journaux ne contiennent que des nombres et des codes d'erreur.

## Les flux (`.github/workflows/`)

| Flux | Quand | Ce qu'il fait |
|---|---|---|
| `voix.yml` | chaque heure, et à la demande | sons des leçons (génération ou contrôle) ; un seul passage à la fois ; arrêt propre à 5 h 30 |
| `video.yml` | toutes les 30 minutes, et à la demande | une vidéo demandée ; sort en quelques secondes s'il n'y en a pas |
| `entretien.yml` | chaque heure | signe de vie de la base, alertes, nettoyage des fichiers |
| `tests.yml` | à chaque envoi sur `main` | pytest (voix et vidéo), sans aucun secret |
| `garder-actif.yml` | le 1er de chaque mois | réactive les flux programmés (GitHub les arrête après 60 jours sans activité) |

Règles de sécurité :
- les flux ne partent que sur une programmation, à la main, ou à un envoi sur `main` ;
- jamais sur une contribution extérieure ;
- le jeton est en lecture seule par défaut ;
- les actions sont épinglées par SHA.

Les passages sont notés dans la base avec 0 minute comptée. La durée réelle est dans les détails
(`minutes_reelles`, `depot = "public"`), car les minutes de ce dépôt public sont gratuites.

## Tester

```bash
pip install -r voix/requirements-tests.txt -r video/requirements-tests.txt
python -m pytest voix video -q
```

## Polices

Les polices Kalam (`video/assets/`) sont sous licence SIL Open Font License (`video/assets/OFL.txt`).

## Droits

**Tous droits réservés — ProfDomi.** Ce dépôt est public pour des raisons techniques. Il ne donne **aucune
licence d'utilisation** : vous ne pouvez ni copier, ni modifier, ni réutiliser ce code sans l'accord écrit de ProfDomi.
