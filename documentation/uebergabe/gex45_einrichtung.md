# Anleitung: GEX45 einrichten (Förderdaten-System)

> **Endstand 09.12.2026 – Server abgebaut.**
>
> **Hinweis:** Der Vorstand hat am 07.12.2026 entschieden, das Förderdaten-System weder zu betreiben noch weiterzuentwickeln. Der GEX45 wurde am 09.12.2026 abgeschaltet und ohne Backup gekündigt. Die Anleitung bleibt erhalten, damit eine Nachnutzung den Server nachbauen kann.

Stand 2026-11-20 (Neuaufbau ohne Altdaten, erster Aufbau am 2026-11-19) · Issue E-16 · Hetzner GEX45 (dedizierter
GPU-Server), Ubuntu 24.04 LTS

> Gepflegte Fassung für die Übergabe. Server-Adresse (`<server-ip>`), Repo-Adresse (`<repo-url>`) und alle
> Zugangsdaten stehen bewusst nicht im Repo, sondern im Passwortmanager der Betreuenden.

## Überblick

Die Anleitung führt in elf Schritten von der Übergabe durch Hetzner bis zum laufenden System.
Jeder Schritt endet mit einer **Prüfung**. Erst wenn die Prüfung klappt, geht es weiter.

| Nr. | Schritt                                         | Dauer ca.                         |
|-----|-------------------------------------------------|-----------------------------------|
| 1   | SSH-Schlüssel hinterlegen, Root-Passwort ändern | 10 min                            |
| 2   | Grundsystem aktualisieren, RAID prüfen          | 15 min                            |
| 3   | Admin-Benutzer anlegen                          | 10 min                            |
| 4   | SSH härten                                      | 10 min                            |
| 5   | Firewall, fail2ban, automatische Updates        | 10 min                            |
| 6   | NVIDIA-Treiber                                  | 20 min                            |
| 7   | Docker und NVIDIA Container Toolkit             | 15 min                            |
| 8   | Repo und `.env`                                 | 20 min                            |
| 9   | Stack starten, System neu aufsetzen             | 60 min + Erstbefüllung über Nacht |
| 10  | Backup einrichten                               | 20 min                            |
| 11  | Zugriff auf Frontend und Admin-Oberflächen      | 30 min                            |

**Schreibweise:**

- `PS>` heißt: auf dem eigenen Windows-Rechner in PowerShell ausführen.
- `#` heißt: auf dem Server als root ausführen.
- `$` heißt: auf dem Server als Admin-Benutzer ausführen.
- `<admin>` steht für den eigenen Benutzernamen auf dem Server.

**Vorab, ohne Server-Zugang:**

- **Hetzner Robot:** Den Auftragsverarbeitungsvertrag (AVV) im Kundenkonto ansehen und, falls noch nicht geschehen,
  abschließen (Datenschutz, Issue E-10 M9).
- **Anthropic Console:** Am Workspace des Claude-Schlüssels ein Monatslimit setzen, bevor die Erstbefüllung in
  Schritt 9e läuft (Vorschlag 50 $). Ein erreichtes Limit fällt still zurück (Betriebshandbuch Abschnitt 13).
- **Passwortmanager:** Die Werte für `.env` (Schritt 8) dort erzeugen und ablegen.

**Grundregel gegen Aussperren:** Bei den Schritten 3–5 bleibt immer eine bestehende SSH-Sitzung
offen. Die neue Anmeldung wird in einem **zweiten** Fenster getestet. Erst wenn sie klappt, wird
das erste Fenster geschlossen.

**Befehle einzeln einfügen:** Werden mehrere Zeilen auf einmal in die SSH-Sitzung eingefügt, entsteht mitunter
Zeichensalat wie `^[[200~` (Bracketed Paste). Darum jeden Befehl einzeln einfügen und ausführen.

## Schritt 1 — SSH-Schlüssel hinterlegen, Root-Passwort ändern

Jede Person, die den Server verwaltet, braucht einen eigenen Schlüssel. Ein gemeinsames Passwort
wird nicht weitergegeben.

```powershell
PS> ssh-keygen -t ed25519                     # nur, wenn ~\.ssh\id_ed25519 noch fehlt
PS> type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh root@<server-ip> "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
```

Beim ersten Verbinden fragt SSH, ob der Host-Key stimmt. Der Fingerabdruck steht in der
Hetzner-Mail. Danach fragt SSH nach dem Root-Passwort aus der Mail.

```powershell
PS> ssh root@<server-ip>
# passwd                                       # neues, langes Root-Passwort, nur im Passwortmanager ablegen
```

**Prüfung:** `ssh root@<server-ip>` meldet sich an, ohne nach dem Passwort zu fragen.

Heißt der eigene Schlüssel nicht `id_ed25519`, bietet SSH ihn nicht an und fragt nach dem Passwort. Dann den Pfad
angeben (`type $env:USERPROFILE\.ssh\<name>.pub | ssh …`) und einen Eintrag in `~\.ssh\config` anlegen, der
später auch die Befehle verkürzt (`ssh gex45`):

```powershell
PS> Add-Content -Encoding ascii $env:USERPROFILE\.ssh\config "`nHost gex45`n  HostName <server-ip>`n  User root`n  IdentityFile ~/.ssh/<name>`n  IdentitiesOnly yes`n"
```

Nach Schritt 3 dort `User root` durch den eigenen Benutzer ersetzen.

Außerdem im Hetzner Robot beim Server ein **Telefonpasswort** setzen. Ohne Telefonpasswort
arbeitet der Rechenzentrums-Support nicht am Server.

## Schritt 2 — Grundsystem aktualisieren, RAID prüfen

```bash
# lsb_release -a                               # erwartet: Ubuntu 24.04.x LTS
# apt update && apt full-upgrade -y
# timedatectl set-timezone Europe/Berlin
# hostnamectl set-hostname foerder-gex45
# cat /proc/mdstat                             # erwartet: md-Geräte mit [UU]
# reboot
```

**Prüfung:** In `/proc/mdstat` steht bei jedem RAID-Gerät `[UU]`, das heißt, beide Platten sind
aktiv. Steht dort `[U_]`, fehlt eine Platte. Dann nicht weitermachen, sondern den Support fragen.

Die Anmeldung meldet „New release '26.04' available“. **Kein** `do-release-upgrade`: Treiber, Container-Toolkit
und diese Anleitung sind auf 24.04 LTS geprüft, und 24.04 bekommt noch jahrelang Sicherheitsupdates.

`lsblk` zeigt `/boot/efi` nur auf `nvme0n1`; die EFI-Partition liegt beim Hetzner-Standard nicht im RAID. Fällt
diese Platte aus, sind die Daten sicher, aber der Server startet erst wieder, wenn die EFI-Partition über das
Rescue-System neu angelegt ist. Beim Plattentausch den Support darauf hinweisen.

## Schritt 3 — Admin-Benutzer anlegen

Für jede verwaltende Person:

```bash
# adduser <admin>                              # Passwort wird für sudo gebraucht
# usermod -aG sudo <admin>
# mkdir -p /home/<admin>/.ssh
# cp /root/.ssh/authorized_keys /home/<admin>/.ssh/   # nur beim eigenen Schlüssel
# chown -R <admin>:<admin> /home/<admin>/.ssh && chmod 700 /home/<admin>/.ssh && chmod 600 /home/<admin>/.ssh/authorized_keys
```

Für eine **zweite Person** wird statt `cp` deren öffentlicher Schlüssel (`id_ed25519.pub`) in
`/home/<admin2>/.ssh/authorized_keys` eingetragen. Verschickt wird nur die `.pub`-Datei, niemals
der private Schlüssel. Ein Startpasswort für `sudo` geht über den Passwortmanager; die Person ändert es
nach der ersten Anmeldung mit `passwd`. Aus der kopierten `authorized_keys` die fremden Zeilen löschen.

**Prüfung im zweiten Fenster:**

```powershell
PS> ssh <admin>@<server-ip>
$ sudo whoami                                  # erwartet: root
```

## Schritt 4 — SSH härten

Root-Anmeldung und Passwort-Anmeldung werden abgeschaltet. Danach kommt man nur noch mit
Schlüssel und eigenem Benutzer auf den Server.

```bash
$ sudo tee /etc/ssh/sshd_config.d/10-haertung.conf > /dev/null <<'EOF'
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
EOF
$ sudo sshd -t && sudo systemctl restart ssh
```

Der Dateiname beginnt mit `10-`. Damit gewinnt die Datei gegen spätere Dateien im selben Ordner,
denn bei SSH gilt der zuerst gelesene Wert.

**Prüfung im zweiten Fenster:**

- `ssh <admin>@<server-ip>` klappt.
- `ssh root@<server-ip>` wird abgewiesen mit „Permission denied (publickey)“.

Root bleibt danach erreichbar über `sudo` aus einem Admin-Konto, über die KVM-Konsole im Hetzner Robot (mit dem
Root-Passwort aus Schritt 1) und über das Rescue-System. Das Root-Passwort bleibt deshalb im Passwortmanager.

## Schritt 5 — Firewall, fail2ban, automatische Updates

```bash
$ sudo ufw allow OpenSSH
$ sudo ufw allow 80/tcp
$ sudo ufw allow 443/tcp
$ sudo ufw enable
$ sudo apt install -y unattended-upgrades
$ sudo dpkg-reconfigure -plow unattended-upgrades    # "Ja" wählen
```

**fail2ban** sperrt Adressen, die sich wiederholt falsch an SSH anmelden. Ubuntu 24.04 schreibt die SSH-Anmeldungen
ins Journal, deshalb das Backend `systemd`:

```bash
$ sudo apt install -y fail2ban python3-systemd
$ printf '[sshd]\nenabled = true\nbackend = systemd\n' | sudo tee /etc/fail2ban/jail.local
$ sudo systemctl enable --now fail2ban
$ sudo systemctl restart fail2ban
```

Die Standardwerte gelten: Sperre für 10 Minuten nach 5 Fehlversuchen in 10 Minuten. Wer sich selbst aussperrt,
wartet 10 Minuten oder entsperrt über die zweite Sitzung: `sudo fail2ban-client set sshd unbanip <ip>`.

**Hinweis zu Docker:** Docker umgeht `ufw` für veröffentlichte Container-Ports. Das ist hier kein
Problem, denn alle Dienste in `docker-compose.yml` binden bereits nur an `127.0.0.1`. Postgres,
Ollama, bge, Backend, Worker, n8n und Metabase sind also von außen nicht erreichbar. Nach außen
offen ist nur der Reverse Proxy aus Schritt 11.

**Prüfung:** `sudo ufw status` zeigt 22, 80 und 443. `sudo fail2ban-client status sshd` zeigt den Jail
`sshd` ohne Fehler. Die SSH-Sitzung bleibt bestehen. Nach etwa einer Stunde dort erneut nachsehen:
`Total failed` muss über 0 liegen, denn Anmeldeversuche von außen treffen jeden Server. Bleibt der Wert 0, liest
fail2ban das Journal nicht.

## Schritt 6 — NVIDIA-Treiber

Die RTX PRO 4000 Blackwell braucht den Treiber ab Serie 570, und zwar die Variante mit **offenen** Kernelmodulen
(`-open`).

```bash
$ sudo apt install -y ubuntu-drivers-common
$ sudo ubuntu-drivers list --gpgpu             # zeigt verfügbare Treiber
$ sudo apt install -y nvidia-driver-<NNN>-server-open nvidia-utils-<NNN>-server
$ sudo reboot
```

Für `<NNN>` die höchste angezeigte Nummer **mit `-server-open`** und mindestens 570 nehmen (Aufbau
2026-11-19: 615, `nvidia-smi` meldet CUDA 13.4).

**Prüfung:** `nvidia-smi` zeigt die Karte mit ca. 24 GB Speicher und die Treiberversion.

## Schritt 7 — Docker und NVIDIA Container Toolkit

Docker kommt aus dem offiziellen Docker-Repository. Das Ubuntu-Paket `docker.io` ist älter und
bringt kein Compose v2 mit.

```bash
$ sudo apt install -y ca-certificates curl gnupg
$ sudo install -m 0755 -d /etc/apt/keyrings
$ sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
$ sudo chmod a+r /etc/apt/keyrings/docker.asc
$ echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list
$ sudo apt update
$ sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
$ sudo usermod -aG docker <admin>             # danach ab- und wieder anmelden
```

Das gilt für jede verwaltende Person. Das `-a` ist wichtig: Ohne es verliert das Konto alle anderen Gruppen,
auch `sudo`. Mitglieder der Gruppe `docker` haben praktisch root-Rechte, darum nur die Admin-Konten.

Dann das NVIDIA Container Toolkit installieren. Es macht die GPU in Containern verfügbar.

```bash
$ curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
$ curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
$ sudo apt update && sudo apt install -y nvidia-container-toolkit
$ sudo nvidia-ctk runtime configure --runtime=docker
$ sudo systemctl restart docker
```

**Prüfung:** `docker run --rm --gpus all ubuntu nvidia-smi` zeigt dieselbe Ausgabe wie in Schritt 6.

## Schritt 8 — Repo und `.env`

Das Repo ist öffentlich, ein einfacher `git clone` genügt; ein Deploy-Key ist nicht nötig.

Damit alle Admins das Repo aktualisieren und die `.env` lesen können, gehört `/srv/foerder` einer
gemeinsamen Gruppe `foerder`. Das setgid-Bit (`2` in `2775`) vererbt die Gruppe an alles Neue. Danach ab- und
wieder anmelden.

```bash
$ sudo groupadd foerder
$ sudo usermod -aG foerder <admin>                     # für jede verwaltende Person
$ sudo mkdir -p /srv/foerder && sudo chown <admin>:foerder /srv/foerder && sudo chmod 2775 /srv/foerder
$ git clone https://github.com/es-sn/foerderdaten-system.git /srv/foerder/app && cd /srv/foerder/app
$ git config core.sharedRepository group
$ chmod -R g+w /srv/foerder/app
$ cp .env.example .env && chmod 640 .env
```

**Weitere Admins** setzen einmal `git config --global --add safe.directory /srv/foerder/app`, sonst verweigert Git die Arbeit im Repo eines
anderen Benutzers („dubious ownership“).

Wurde schon ohne Gruppe geklont: `sudo chown -R <admin>:foerder /srv/foerder`,
`sudo chmod -R g+rwX /srv/foerder`, `sudo find /srv/foerder -type d -exec chmod g+s {} +`.

Die Geheimnisse erzeugt der Server selbst und schreibt sie direkt hinein (kein Kopieren über die Zwischenablage).
Der mittlere Befehl steht absichtlich zweimal: erst `N8N_ENCRYPTION_KEY`, dann `JWT_SECRET`.

```bash
$ sed -i "s/HIER_SICHERES_PASSWORT_EINSETZEN/$(openssl rand -hex 32)/g" .env
$ sed -i "0,/HIER_32_BYTE_HEX_SCHLUESSEL_EINSETZEN/s//$(openssl rand -hex 32)/" .env
$ sed -i "0,/HIER_32_BYTE_HEX_SCHLUESSEL_EINSETZEN/s//$(openssl rand -hex 32)/" .env
$ sed -i "s/HIER_API_PASSWORT_EINSETZEN/$(openssl rand -hex 24)/" .env
$ sed -i 's/^PYTHON_ENV=development/PYTHON_ENV=production/; s/^# SERVER_DOMAIN=/SERVER_DOMAIN=/; s/^# COMPOSE_FILE=/COMPOSE_FILE=/' .env
$ echo "SUCHPROFIL_TIMEOUT=60" >> .env                # GPU: Ableitung 4–8 s statt 2–3 min (B-28)
$ nano .env                                           # nur CLAUDE_API_KEY eintragen
$ grep -E '^(POSTGRES_PASSWORD|N8N_ENCRYPTION_KEY|JWT_SECRET|FOERDER_API_PASSWORD)=' .env   # → Passwortmanager
```

`grep -n 'HIER_' .env` zeigt danach nur noch `METABASE_PASSWORD` und `RESEND_API_KEY`; beide braucht der Server
nicht.

| Variable                                    | Wert auf dem Server                                         |
|---------------------------------------------|-------------------------------------------------------------|
| `PYTHON_ENV`                                | `production` (schaltet Swagger und CORS `*` ab)             |
| `POSTGRES_PASSWORD`                         | neu erzeugen                                                |
| `JWT_SECRET`                                | neu erzeugen (alle müssen sich neu anmelden)                |
| `N8N_ENCRYPTION_KEY`                        | neu erzeugen; es werden keine alten n8n-Daten übernommen    |
| `CLAUDE_API_KEY`                            | eigenen Key für den Server in der Anthropic Console anlegen |
| `FOERDER_API_EMAIL`, `FOERDER_API_PASSWORD` | technisches Konto, mit dem n8n die API aufruft (Schritt 9c) |
| `CORS_ORIGINS`                              | `["https://foerder.example.org"]`                              |
| `SERVER_DOMAIN`                             | `foerder.example.org` (Schritt 11)                             |
| `COMPOSE_FILE`                              | `docker-compose.yml:docker-compose.server.yml` (Schritt 9a) |
| übrige                                      | wie auf dem Entwicklungsrechner                             |

Geheimnisse werden nicht per Mail oder Chat übertragen. Sie werden direkt in `nano` eingefügt
oder über den Passwortmanager weitergegeben.

**Prüfung:** `docker compose config --quiet` meldet keinen Fehler.

## Schritt 9 — Stack starten, System neu aufsetzen

**Entscheidung 2026-11-17:** Der Server startet bei null. Es werden **keine Daten** vom
Entwicklungsrechner übernommen, also keine Anfragen, Organisationen, Merklisten, n8n-Historie und
kein Metabase-Inhalt. Der Förderbestand wird neu gecrawlt. Kuratierte Programme kommen aus
`kuratiert/` im Repo; in der veröffentlichten Fassung enthält der Ordner nur das Format.

Verloren geht dagegen:

- **ein** von Hand eingegebenes Programm (AP-27). Es muss neu eingegeben werden.
- das Metabase-Dashboard mit seinen Fragen. Es existiert nur in der alten Metabase-Datenbank.

Die Entwicklungsdatenbank bleibt bis zur Übergabe als Archiv bestehen.

### 9a — GPU für Ollama freigeben

In `docker-compose.yml` hat Ollama keine GPU-Freigabe. bge-m3 bleibt bewusst auf der CPU (siehe Betriebshandbuch,
Abschnitt „Zielserver“). Die Freigabe steht in der Ergänzungsdatei `docker-compose.server.yml` im Repo:

```yaml
services:
  ollama:
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [ gpu ]
```

Auf dem Server legt man in `.env` diese Zeile an:
`COMPOSE_FILE=docker-compose.yml:docker-compose.server.yml`. Danach liest jedes
`docker compose` automatisch beide Dateien. Dieselbe Datei enthält auch den Reverse Proxy Caddy (Schritt 11);
er startet erst, wenn `SERVER_DOMAIN` gesetzt ist.

### 9b — Stack starten, Schema anlegen, Modelle laden

```bash
$ cd /srv/foerder/app
$ docker compose up -d --build                # Postgres legt foerderdb, n8n, metabase leer an
$ docker compose exec backend alembic upgrade head
$ docker exec foerder_ollama ollama pull llama3.2:3b
$ docker exec foerder_ollama ollama pull qwen2.5:7b
```

Alembic läuft im Backend-Container. Der Code ist dort eingebunden, `alembic` ist in
`requirements.txt` enthalten.

**Prüfung:**

- `docker compose ps` zeigt alle Dienste als `running` oder `healthy`. bge braucht beim ersten
  Start bis zu 5 Minuten, weil das Modell lädt.
- `docker compose exec backend alembic current` zeigt `(head)`.
- `curl -s 127.0.0.1:8000/health` meldet die Datenbank als erreichbar.

### 9c — Konten anlegen

Gebraucht werden ein Konto je Beraterin und ein technisches Konto für n8n. Dessen Zugangsdaten
stehen in `FOERDER_API_EMAIL` und `FOERDER_API_PASSWORD`.

Dafür gibt es das Werkzeug `scripts/nutzer.py` (E-18). Es fragt das Passwort verdeckt ab oder
erzeugt mit `--erzeugen` ein zufälliges.

```bash
$ docker compose exec backend python scripts/nutzer.py anlegen --email <adresse> --name "<Name>" --erzeugen
$ docker compose exec backend python scripts/nutzer.py anlegen --email <FOERDER_API_EMAIL> --name n8n --rolle technik
$ docker compose exec backend python scripts/nutzer.py liste
```

Beim n8n-Konto das Passwort aus `FOERDER_API_PASSWORD` eingeben. Erzeugte Passwörter gehen über
den Passwortmanager an die Beraterinnen, nicht per Mail.

Alle Beraterinnen sehen alle Fälle (Entscheidung 2026-11-17, C-30). Das n8n-Konto mit der Rolle
`technik` darf nur `POST /alert/run` aufrufen; jeder andere Fach-Endpunkt antwortet ihm mit 403.

**Prüfung:** `liste` zeigt alle Konten als `aktiv`. Ein Login im Frontend klappt.

### 9d — n8n-Workflows einspielen

Eingespielt werden nur die Automatisierungs-Workflows. Die sechs Formular-Workflows `form_*` stammen
aus der Zeit vor dem React-Frontend und werden **nicht** eingespielt (Entscheidung 2026-11-17, C-30).
Das n8n-Konto darf keine Falldaten bearbeiten, deshalb würden sie mit 403 scheitern.

```bash
$ for wf in daily_antragsstatus weekly_pipeline weekly_alerts manual_crawler manual_pipeline manual_ki_stufe2 manual_ki_stufe3; do
    docker exec foerder_n8n n8n import:workflow --input=/home/node/workflows/$wf.json
  done
```

`docker exec foerder_n8n n8n list:workflow` zeigt danach sieben Workflows. Nicht ein zweites Mal importieren, sonst
liegt jeder doppelt da.

**Oberfläche öffnen:** n8n ist nur über einen SSH-Tunnel erreichbar (Einzelheiten Schritt 11). Auf dem eigenen
Rechner in einem eigenen Fenster, das offen bleibt:

```powershell
PS> ssh -N -L 5678:127.0.0.1:5678 -L 3000:127.0.0.1:3000 <admin>@<server-ip>
```

Meldet SSH `Address already in use`, läuft lokal noch n8n oder Metabase; dann andere lokale Ports nehmen
(`-L 15678:127.0.0.1:5678`, im Browser `http://localhost:15678`). Beim ersten Aufruf von `http://localhost:5678`
verlangt n8n ein **Owner-Konto**: langes Passwort, im Passwortmanager ablegen. Das ist ein neues Passwort, nicht
der `N8N_ENCRYPTION_KEY`. Der Schlüssel verschlüsselt nur die in n8n gespeicherten Zugangsdaten und darf sich nie
ändern.

**Aktivieren** (Schalter oben rechts im Workflow, je nach Version „Active“ oder „Publish“), schrittweise:

- „Täglicher Antragsstatus (D-23)“ sofort (reine Regel, keine Kosten)
- „Wöchentliche Verarbeitung“ nach der Erstbefüllung (9e); sie extrahiert nur Neues und Geändertes
- „Wöchentliche Alert-Mails (AP-08)“ erst, wenn der Mailversand steht (C-07, Anbieter offen)

Die vier manuellen Workflows sind Startknöpfe und brauchen keine Aktivierung. Sobald die wöchentliche
Verarbeitung auf dem Server läuft, sie im n8n des Entwicklungsrechners abschalten, sonst läuft alles doppelt.

**Prüfung:** `docker exec foerder_n8n n8n list:workflow --active=true` zeigt genau die aktivierten Workflows.

### 9e — Förderbestand erstbefüllen

Erst crawlen, dann die KI-Pipeline laufen lassen. Die Quellen legt der Crawler selbst an.
`source=all` umfasst auch `kuratiert`.

```bash
$ curl -s -X POST "http://127.0.0.1:8001/pipeline/crawler?source=all"
$ docker compose logs -f worker               # warten, bis alle Quellen fertig sind
$ curl -s -X POST "http://127.0.0.1:8001/pipeline/ki"
```

**Achtung, Kosten:** Die KI-Pipeline extrahiert den ganzen Bestand neu (Aufbau 2026-11-19: 1.154 Programme in
Stufe 2, 750 Claude-Fallbacks, **8,39 $**, gut 2,5 Stunden für alle Stufen; Einzelheiten C-31). Was qwen nicht sicher
genug liest, geht an Claude. Den Lauf erst nach Freigabe der Kosten starten und vorher das Monatslimit im
Anthropic-Workspace prüfen (siehe „Vorab“).

Fortschritt im Worker-Log: `docker compose logs worker | grep -E 'Crawler abgeschlossen|Extraktion:'`. Die
Extraktionszeile nennt OK (davon via Claude), verschoben und Fehler.

**Prüfung:**

- `docker exec -i foerder_postgres psql -U foerder -d foerderdb -c "select count(*) from foerderprogramme;"`
  zeigt rund 1.300 Programme (Aufbau 2026-11-19: 1.333). Der Entwicklungsrechner zählt mehr, weil dort noch
  Altbestand außerhalb des regionalen Zuschnitts liegt; sichtbar sind dort ähnlich viele.
- Die kuratierten Programme sind dabei (Aufbau 2026-11-19: 120; ohne eigene Dateien in `kuratiert/`: 0):
  `docker exec -i foerder_postgres psql -U foerder -d foerderdb -c "select count(*) from foerderprogramme f join quellen q on q.id = f.quellen_id where q.name = 'Kuratiert (Fachbereich)';"`
- `docker exec foerder_ollama ollama ps` zeigt während des Laufs „100% GPU“.

**Messung für C-31** (beim Aufbau 2026-11-19 erledigt, bei einem Neuaufbau zum Vergleich): drei Zahlen festhalten:

- Dauer von Stufe 2 und Zahl der Programme. Beides steht im Worker-Log: `docker compose logs worker`.
- Dauer von Stufe 3 (Embedding auf der CPU), ebenfalls im Worker-Log. Erwartet werden grob 1–3 Stunden.
- Zahl der Claude-Fallbacks und ihre Kosten:
  `docker exec -i foerder_postgres psql -U foerder -d foerderdb -c "select count(*), round(sum(kosten_usd)::numeric,2) from ki_kosten_log where aufruf_typ='fallback_extraktion';"`

Daraus ergeben sich die Laufzeit je Programm und die Fallback-Quote. Beides kommt ins
Betriebshandbuch (Abschnitt „Zielserver“) und in C-31.

### 9f — Metabase neu einrichten

Beim ersten Aufruf im Tunnel fragt Metabase nach einem Admin-Konto. Ein langes Passwort wählen (D-06). Danach die
Datenbank `foerderdb` als Datenquelle verbinden. Das alte Dashboard wird nur
bei Bedarf neu gebaut.

## Schritt 10 — Backup einrichten

Das Windows-Skript `backup_db.ps1` läuft auf dem Server nicht. Bis es eine Linux-Fassung gibt,
übernimmt das ein Cron-Job mit derselben Logik: alle drei Datenbanken, 30 Tage aufbewahren.

```bash
$ sudo mkdir -p /srv/backups && sudo chown <admin>:foerder /srv/backups && sudo chmod 2750 /srv/backups
$ crontab -e
```

Folgende Zeile eintragen. Sie steht in einer Zeile, weil Cron keine Zeilenumbrüche kennt.

```
0 3 * * * umask 027; for db in foerderdb n8n metabase; do docker exec foerder_postgres pg_dump -U foerder -Fc $db > /srv/backups/${db}_$(date +\%Y\%m\%d).dump; done; find /srv/backups -name '*.dump' -mtime +30 -delete
```

Ein Backup auf derselben Maschine schützt nicht vor dem Verlust des Servers. Deshalb kommt eine **Hetzner Storage Box**
dazu. Die kleinste reicht, Kosten laut Preisliste prüfen. Sie wird per
`rsync` über SSH befüllt. Dieser Teil folgt, sobald die Storage Box gebucht ist.

`umask 027` legt die Dumps mit `rw-r-----` an: Sie enthalten Anfragen und sind für andere Benutzer nicht lesbar.

**Prüfung:** Am nächsten Morgen liegen drei Dateien in `/srv/backups`, laut `ls -l` mit `-rw-r----- <admin> foerder`.
Sofort testen lässt sich der Probe-Restore:

```bash
$ for db in foerderdb n8n metabase; do docker exec foerder_postgres pg_dump -U foerder -Fc $db > /srv/backups/${db}_test.dump; done
$ docker exec foerder_postgres createdb -U foerder restore_test
$ docker exec -i foerder_postgres pg_restore -U foerder -d restore_test < /srv/backups/foerderdb_test.dump
$ docker exec -i foerder_postgres psql -U foerder -d restore_test -c "select count(*) from foerderprogramme;"
$ docker exec foerder_postgres dropdb -U foerder restore_test && rm /srv/backups/*_test.dump
```

Die Zählung muss mit dem Live-Bestand übereinstimmen.

## Schritt 11 — Zugriff auf Frontend und Admin-Oberflächen

### Admin-Oberflächen: nur über SSH-Tunnel

Metabase, n8n und die API sind nicht öffentlich erreichbar. Wer sie braucht, öffnet einen Tunnel:

```powershell
PS> ssh -N -L 3000:127.0.0.1:3000 -L 5678:127.0.0.1:5678 -L 8000:127.0.0.1:8000 <admin>@<server-ip>
```

Danach im Browser `http://localhost:3000` für Metabase und `http://localhost:5678` für n8n
aufrufen, wie bisher lokal.

### Frontend für die Beraterinnen: https://foerder.example.org

**Entscheidung 2026-11-18 (IT-Verantwortlicher der Stiftung):** öffentlich über die Subdomain `foerder.example.org`
mit HTTPS, nicht per VPN. Anmeldung über persönliche Konten (Schritt 9c). Datenschutz: E-10.

Caddy (`docker-compose.server.yml`, Konfiguration `docker/caddy/Caddyfile`) liefert das gebaute Frontend aus,
reicht `/api` ohne Präfix an das Backend weiter und holt das Zertifikat selbst bei Let's Encrypt.

1. **DNS:** Der IT-Verantwortliche legt für `foerder.example.org` einen A-Eintrag auf `<server-ip>` an (und einen
   AAAA-Eintrag auf die IPv6, falls vorhanden). Prüfen: `nslookup foerder.example.org` zeigt die Server-IP.
2. **`.env`:** `SERVER_DOMAIN=foerder.example.org` und `CORS_ORIGINS=["https://foerder.example.org"]` (Schritt 8).
3. **Frontend bauen** (Node läuft dafür nur im Container, auf dem Server ist keine Installation nötig):
   ```bash
   $ cd /srv/foerder/app
   $ docker run --rm -v "$PWD/frontend":/app -w /app node:22.21.1-alpine sh -c "npm ci && npm run build"
   ```
4. **Caddy starten:** `docker compose up -d caddy` (läuft er schon seit 9b, nach dem Bau
   `docker compose restart caddy`), Log mit `docker compose logs -f caddy` verfolgen, bis das
   Zertifikat geholt ist („certificate obtained successfully“). Ports 80 und 443 sind seit Schritt 5 offen.

**Prüfung:**

- `https://foerder.example.org` zeigt die Anmeldeseite, das Schloss im Browser ist geschlossen.
- `curl -s https://foerder.example.org/api/health` meldet `"status":"ok"`.
- `https://foerder.example.org/api/docs` liefert 404 (Swagger ist mit `PYTHON_ENV=production` aus).

## Danach

- **Nachmessen:** Die Liste aus dem Betriebshandbuch abarbeiten, Abschnitt „Zielserver“:
  Suchprofil-Ableitung B-28 und Extraktions-A/B.
- **Suchprofil-Ableitung (B-28):** Die Messung kostet nichts, sie nutzt nur Ollama.
  ```powershell
  PS> .venv\Scripts\python.exe scripts\messe_suchprofil.py export --ausgabe $env:TEMP\b28_faelle.json
  PS> scp $env:TEMP\b28_faelle.json <admin>@<server-ip>:/tmp/
  ```
  ```bash
  $ docker cp /tmp/b28_faelle.json foerder_backend:/tmp/
  $ docker compose exec backend python scripts/messe_suchprofil.py messen --eingabe /tmp/b28_faelle.json
  $ rm /tmp/b28_faelle.json && docker exec foerder_backend rm /tmp/b28_faelle.json
  ```
  Die Datei enthält echte Anfragedaten. Danach auch die lokale Kopie in `%TEMP%` löschen.
- **n8n-Läufe:** Die n8n-Zeitpläne laufen jetzt auch nachts; der Statuslauf D-23 kam am 2026-11-21 um 01:00 (E-08 abgeschlossen, D-26 erledigt).
  Den Wochenlauf auf dem Entwicklungsrechner abschalten, damit nichts doppelt läuft.
- **E-Mail-Versand (C-07, Anbieter offen):** Hetzner sperrt die Ports 25 und 465. Alert-Mails laufen deshalb über
  einen HTTPS-Dienst wie Resend oder über SMTP auf Port 587. Der Code spricht heute Resend an (`api/alert_engine.py`);
  bei einem anderen Anbieter muss der Versand dort angepasst werden.
- **Alarm bei Claude-Ausfall oder Kostensprung (optional, Review-Maßnahme 29):** Fällt Claude aus, läuft das System
  still ohne KI-Bewertung weiter. Einfachster Weg: in der Anthropic Console eine Benachrichtigung für das
  Workspace-Limit einrichten und wöchentlich `ki_kosten_log` ansehen (Abfrage im Betriebshandbuch, Abschnitt 13).
  Ein eigener Alarm in n8n steht als Empfehlung 11 in der Systembeschreibung.
- **Modellwechsel (A8a, E-14):** Vor A11 ausführen, weil A11 Gold-Set und Baselines löscht. Messung mit
  `CLAUDE_MODELL=claude-sonnet-5-5` nach Freigabe der Kosten (rund 10 $),
  Ablauf in `documentation/architektur_review_umsetzung.md`, Abschnitt „Offen bis zur Übergabe“.
- **Updates des Systems:**
  ```bash
  $ cd /srv/foerder/app && git pull && docker compose up -d --build
  $ docker run --rm -v "$PWD/frontend":/app -w /app node:22.21.1-alpine sh -c "npm ci && npm run build"   # nur bei Änderungen in frontend/
  ```

## Quellen

- Hetzner, Übergabemail zum Server GEX45-1 vom 2026-11-13: Zugangsart, IP-Adressen,
  Portsperre 25/465, Telefonpasswort
- Hetzner Docs, Root-Server-Guide:
  https://docs.hetzner.com/de/robot/dedicated-server/getting-started/root-server-guide
- Docker Docs, „Install Docker Engine on Ubuntu“: https://docs.docker.com/engine/install/ubuntu/
- NVIDIA, „Installing the NVIDIA Container Toolkit“:
  https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html
- Ubuntu Server Docs, „NVIDIA drivers installation“:
  https://documentation.ubuntu.com/server/how-to/graphics/install-nvidia-drivers/
- Repo: `docker-compose.yml` (Port-Bindungen, Volumes), `.env.example`, `scripts/backup_db.ps1`,
  `scripts/nutzer.py`, `crawler/registry.py`, `frontend/vite.config.ts` (`/api`-Proxy)
- `documentation/betriebshandbuch.md`, Abschnitte 3 und 4 (Crawler, KI-Pipeline), 6 (Backup) und
  „Zielserver“; Issues E-16, E-18, C-31 (interne Issue-Historie, nicht veröffentlicht)
- Entwicklungsdatenbank, Abfrage vom 2026-11-17: 113 handgepflegte Programme, davon 112 aus
  `kuratiert/` und 1 Direkteingabe; GEX45 nach der Erstbefüllung 2026-11-19: 120 kuratierte Programme
