# Disponibilités

Réunit plusieurs agendas (commune, Squareflow, famille) en **une seule page publique**
qui n'affiche que des plages « Occupé ».

Aucun intitulé, lieu, participant ou description ne sort des agendas : `build.py` ne
retient que les couples début/fin, les fusionne, et écrit la page. Même en lisant le
code source de la page publiée, on ne voit que `{"s": "...", "e": "..."}`.

## Mise en place (une fois, ~10 minutes)

### 1. Créer le dépôt

Dépôt **public** (GitHub Pages est gratuit sur les dépôts publics ; en privé il faut un
plan payant). Le code est public, les liens d'agenda ne le sont pas — ils vivent dans
les *secrets*, jamais dans le dépôt.

### 2. Récupérer les trois liens ICS

| Agenda | Où |
|---|---|
| Outlook / Microsoft 365 | Calendrier → ⚙ Paramètres → *Calendriers partagés* → Publier → **Lien ICS** |
| Google Agenda | Paramètres de l'agenda → *Intégrer l'agenda* → **Adresse secrète au format iCal** |

Dans Outlook, choisir **« Peut afficher tous les détails »** à la publication : le script
a besoin des horaires réels, et c'est lui qui jette tout le reste. Un lien publié en
« disponibilité uniquement » marche aussi, mais certains serveurs y perdent les
récurrences.

### 3. Déposer les secrets

*Settings → Secrets and variables → Actions → New repository secret*

- `ICS_COMMUNE`
- `ICS_SQUAREFLOW`
- `ICS_FAMILLE`

Les noms n'ont pas d'importance tant qu'ils commencent par `ICS_` — pour en ajouter un
quatrième, créer le secret puis l'ajouter au bloc `env:` de `.github/workflows/update.yml`.

### 4. Activer Pages

*Settings → Pages → Source : **GitHub Actions*** (pas « Deploy from a branch »).

### 5. Lancer

*Actions → Mettre à jour les disponibilités → Run workflow*

La page apparaît sur `https://<utilisateur>.github.io/<dépôt>/` et se régénère
**toutes les heures**.

## Réglages

En tête de `build.py` :

| Constante | Effet |
|---|---|
| `WEEKS_AHEAD` | Horizon publié (12 semaines) |
| `WEEKS_BACK` | Passé conservé, pour que la flèche ← reste utile |
| `ROUND_TO_MINUTES` | `0` = horaires exacts. `30` arrondit les plages, pour ne pas laisser deviner la durée réelle d'un rendez-vous |
| `MIN_MINUTES` | Ignore les micro-événements (rappels, trajets) |

Les heures affichées (8h–23h) sont dans `template.html`, constante `DAY_START` / `DAY_END`.
Une plage qui déborde est épinglée en repère au bord de la colonne — jamais masquée.

## Ce qui n'est pas compté comme occupé

- événements marqués *disponible* / `TRANSP:TRANSPARENT` (congés visibles, rappels)
- événements annulés
- `X-MICROSOFT-CDO-BUSYSTATUS: FREE`

Pour qu'un jour de congé apparaisse comme occupé, le passer en *Occupé* dans Outlook.

## Si une source est injoignable

Le script **s'arrête et ne republie rien**. La page précédente reste en ligne.
Afficher une page amputée d'un agenda reviendrait à annoncer « libre » sur un créneau
déjà pris — c'est le seul vrai risque de cet outil, donc l'échec est volontairement
bruyant : le workflow passe au rouge et GitHub envoie un mail.

## Entretien

GitHub désactive les workflows planifiés après **60 jours sans activité** dans le dépôt.
Un mail prévient ; un clic sur *Enable workflow* suffit. Un commit de temps en temps
remet le compteur à zéro.

## En local

```bash
pip install icalendar recurring-ical-events
ICS_COMMUNE="https://..." ICS_FAMILLE="https://..." python build.py
open public/index.html
```
