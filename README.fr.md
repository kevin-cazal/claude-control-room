# claude-control-room

*[English version: README.md](README.md)*

Transformer une machine Linux en un endroit où Claude Code est **toujours allumé**, avec une
session par projet, et piloter le tout **depuis son téléphone** avec l'app Claude.

- Chaque dossier de projet a sa propre session `claude remote-control`, dans tmux, lancée au
  démarrage.
- Un dossier à part, la **control room**, ne correspond à aucun projet : c'est là qu'on demande à
  Claude l'état de la machine (« qu'est-ce qui prend de la mémoire ? »), son planning, ses
  fichiers, et c'est elle qui lance ou suit les autres sessions.
- Une skill, `agent-machine`, permet à Claude d'afficher la RAM et les sessions, d'arrêter celles
  qui dorment et de les relancer, sans jamais arrêter la control room avec laquelle on parle.

## Ce qu'il faut

- Une machine Linux avec systemd qui reste allumée : vieux portable, mini PC, VM, serveur.
  Testé sur Debian 13. 8 Go de RAM suffisent pour une dizaine de projets.
- `tmux`, `python3`, `git` : `sudo apt install tmux python3 git`
- Un compte claude.ai qui donne accès à Claude Code (Pro, Max, Team ou Enterprise).
- Claude Code : `curl -fsSL https://claude.ai/install.sh | bash`

## Installation

```bash
git clone https://github.com/kevin-cazal/claude-control-room.git
cd claude-control-room
./install.sh                 # options : --hub-name NOM  --permission-mode MODE  --no-boot
claude                       # une fois, pour se connecter ; puis /exit
claude-agents start
```

Dans l'app Claude, onglet **Code** : la control room apparaît sous le nom
`<nom-machine>-control-room` en moins d'une minute. Ouvrez-la et demandez
*« quel est l'état de la machine ? »*.

L'installeur affiche les étapes qu'il n'a pas pu faire. On peut le relancer sans risque : il
n'écrase jamais un fichier que vous avez modifié (il garde une copie `.bak`).

### Ou avec Docker

```bash
MACHINE_NAME=monpc docker compose up -d --build
docker exec -it control-room claude      # se connecter une fois, puis /exit
```

Tout tourne dans un seul conteneur : voir [docker/README.md](docker/README.md).

### Ajouter un projet

```bash
claude-tmux ~/code/mon-projet --detach    # démarre tout de suite, et à chaque démarrage
```

## Commandes utiles

| Commande | Effet |
|---|---|
| `claude-agents status` | les sessions en cours |
| `claude-agents start` / `stop` / `restart` | tous les projets enregistrés |
| `claude-agents remove DOSSIER` | oublier un projet (ses fichiers ne sont pas touchés) |

En pratique on les tape rarement : on demande à la control room (« arrête les sessions qui
dorment depuis deux jours », « relance mon-projet »).

## Réglages

`~/.config/claude-agents/config` :

- `HUB_NAME` : le dossier de la control room dans votre home. Le nettoyage ne l'arrête jamais.
- `PERMISSION_MODE` : ce que Claude peut faire sans demander. `default` demande avant chaque
  commande, dans l'app. `bypassPermissions` ne demande jamais : **uniquement sur une machine
  dédiée à Claude, sans rien d'irremplaçable dessus**, et sans secrets qui traînent.

## Mémoire

Une session coûte ~260 Mo au repos, plus **~200–300 Mo par conversation ouverte**, jusqu'à ce
qu'on l'arrête. Une session arrêtée garde son historique, son lien s'ouvre toujours, et un
message envoyé attend qu'on la relance.

## Renommer la control room

`./rename-hub.sh ancien-nom nouveau-nom` : déplace le dossier, la mémoire et l'historique de
Claude, et les réglages. La conversation depuis laquelle on le lance s'arrête (après 20 s).

## En option

- [`optional/drive-exchange`](optional/drive-exchange/README.md) : un dossier Google Drive
  partagé pour échanger des fichiers entre le téléphone et la machine.
- Les **connecteurs claude.ai** (Google Agenda, Microsoft 365, Notion…) s'ajoutent sur claude.ai,
  *Paramètres → Connecteurs*. Ils sont liés au compte, rien à installer sur la machine.

## Sécurité, en bref

- Quiconque ouvre votre compte claude.ai peut lancer des commandes sur cette machine : mot de
  passe solide et double authentification.
- Ne jamais commiter `~/.claude/.credentials.json` ni `~/.config/rclone/rclone.conf`.
