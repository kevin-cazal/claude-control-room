# Running the control room in Docker

*Version française plus bas.*

The whole kit in one container: the control room and every project session run inside it, as a
normal user. You only need Docker on the machine.

## Start

```bash
git clone https://github.com/kevin-cazal/claude-control-room.git
cd claude-control-room
MACHINE_NAME=mybox docker compose up -d --build
docker compose logs -f              # it says it is waiting for a login
docker exec -it control-room claude # log in, then type /exit
```

A few seconds after the login, the control room appears in the Claude app (Code tab) as
`mybox-control-room`. `MACHINE_NAME` is just the first part of that name; pick one per machine.

## Add a project

```bash
docker exec -it control-room bash
git clone https://github.com/you/my-project.git ~/my-project
claude-tmux ~/my-project --detach
```

Or ask the control room to do it. To work on folders of the host, mount them in
`docker-compose.yml` (see the commented `volumes` line) and register them the same way.

## What is kept

Everything is in the `home` volume (`/home/claude`): the Claude login, memory, conversations,
settings, the project list and the projects themselves. `docker compose down` keeps it,
`docker compose down -v` **deletes it**. Rebuilding the image (`up -d --build`) keeps it too.

Back up the volume:
`docker run --rm -v claude-control-room_home:/h -v "$PWD":/b debian tar czf /b/home.tgz -C /h .`

## Settings

In `docker-compose.yml`, or as variables before `docker compose up`:

| Variable | Default | |
|---|---|---|
| `MACHINE_NAME` | `docker` | first part of the session names in the app |
| `HUB_NAME` | `control-room` | the control room's folder |
| `PERMISSION_MODE` | `bypassPermissions` | `default` to approve each command in the app |

## Limits

- No systemd in the container: sessions start with the container, and Docker's
  `restart: unless-stopped` brings the container back after a reboot (Docker itself must start at
  boot: `sudo systemctl enable docker`).
- The `agent-machine` skill reports the container's memory, which is the host's unless you set a
  limit (`mem_limit` in the compose file).
- The optional rclone Drive mount needs FUSE, which is awkward in a container. Mount the folder
  on the host and add it as a volume instead.
- Claude Code updates itself inside the volume; rebuilding the image does not downgrade it.

---

## En français

```bash
git clone https://github.com/kevin-cazal/claude-control-room.git && cd claude-control-room
MACHINE_NAME=monpc docker compose up -d --build
docker exec -it control-room claude   # se connecter, puis /exit
```

La control room apparaît dans l'app Claude (onglet Code) sous le nom `monpc-control-room`.
Tout ce qui doit être gardé (connexion, mémoire, projets) est dans le volume `home` :
`docker compose down -v` l'efface. Pour ajouter un projet :
`docker exec -it control-room claude-tmux ~/mon-projet --detach`.
