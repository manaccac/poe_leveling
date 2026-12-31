# Contrat de partage des parties (v1)

Client : `fleche/` (Python). Serveur : PoE Hub, `serveur/` (Spring Boot). Phase actuelle : entre amis, en local, rien de déployé.

## Authentification et vie privée
- Même code d'accès que PoE Hub (même en-tête HTTP que les routes existantes).
- `X-Install-Token` : 32 caractères hexadécimaux aléatoires par installation, sans compte.
- Partage désactivé par défaut ; envoi et réception se règlent séparément.
- Jamais de nom de compte, de personnage, de zone affichée ni de capture d'écran. On n'envoie pas `nom`, `destination`, `affichages`, `instance`.

## Enregistrement
Vient d'une partie de `fleche/atlas/<zone>/` (`<nom>.json` + `<nom>_carte.png`).

| Champ | Source | Limite |
|---|---|---|
| `id` | SHA-256 hex de zone + instance + octets du PNG | 64 caractères |
| `zone` | `zone` | `^[0-9]_[0-9A-Za-z_]{1,32}$` |
| `came_from`, `went_to` | `venait_de`, `parti_vers` | chaîne ou null, 64 max |
| `entry` | `entree` | [x, y] entiers |
| `exit` | `sortie` | [x, y] ou null |
| `doors` | `portes` | 50 points max |
| `path` | `trajet` | 5 à 5000 points |
| `waypoint` | `waypoint` | facultatif, `true` si la partie commence au waypoint |
| `boss` | `boss` | facultatif, `{"name": "…", "pos": [x, y]}`, nom 64 max |
| `map_png` | `_carte.png` en base64 | 200 Ko et 4096×4096 max |

Coordonnées entre 0 et 4095.

## Routes
- `POST /api/v1/layouts` : `{"format":1,"game":"poe1","patch":"3.30","records":[...]}` (20 max). Réponse `{"accepted":n,"duplicates":n,"rejected":[{"id":"…","reason":"…"}]}`.
- `GET /api/v1/layouts?game=poe1&patch=3.30&cursor=0&limit=50` : `{"records":[...],"next_cursor":n}`. N'inclut pas les envois du jeton appelant. `records` vide = à jour.
- `DELETE /api/v1/layouts/mine` : efface les envois du jeton.

## Côté client
- Les parties reçues vont dans un dossier à part (`atlas_partage/<zone>/`), jamais mélangées aux tiennes, et validées à l'arrivée (limites ci-dessus).
- Sans réseau, l'overlay marche comme avant ; aucun appel réseau dans la boucle de jeu.

## Partage ouvert à tous
- Avec `POEHUB_LAYOUTS_PUBLIC=true`, les routes `/api/v1/layouts` se passent du code d'accès ; tout le reste l'exige.
- Plafonds : 40 parties par zone et par version (3 par jeton, comptées à part pour celles au waypoint et celles avec un boss), 250 zones, 600 parties par jeton, 500 Mo au total, 150 Mo téléchargés par jour (réponse 429 au-delà).
- Seules les versions du jeu listées par `POEHUB_PATCHES` sont acceptées. Zone pleine : refus `zone_full`.
