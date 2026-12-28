# Gemeinsame App-Steuerung v1.0

Die Steuerung läuft lokal über die Kommandozeile, JSON-RPC 2.0 oder MCP über stdio. Alle drei Programme können einzeln installiert und als getrennte Prozesse gestartet werden. Die folgenden Beispiele verwenden eine synthetische Eingabe. Die Versionsnummer des Protokolls ist unabhängig von der Programmversion.

## Start und Erkennung

Jede Zeile wird im jeweiligen Projektverzeichnis ausgeführt. Die Python-Umgebung des Projekts muss eingerichtet sein. Bei DNA steht nach der Einrichtung auf Windows auch `.\DNA.cmd` als Ersatz für `python DNA_Software/Launcher/dna_cli.py` zur Verfügung.

```powershell
python -m llm_autotune_bot capabilities
python agent.py capabilities
python DNA_Software/Launcher/dna_cli.py capabilities
```

Der Aufruf meldet `app`, `version`, `platform`, `protocolVersion`, `navigationScope`, `modelEndpointConfigured` und die Zuordnung `actions[].cli` zu `actions[].mcp`. `remoteAllowed` beschreibt die Freigabe durch den Host. Eine eingetragene Adresse belegt noch keine Erreichbarkeit. Die Erkennung startet weder Modelle noch Downloads.

| CLI | MCP-Standardname | MCP-Argumente | Wirkung |
|---|---|---|---|
| `capabilities` | `capabilities` | `{}` | Funktionen und Plattform prüfen |
| `model-list` | `model_list` | `{}` | Modell-IDs des konfigurierten Servers abrufen |
| `model-answer -` | `model_answer` | `{"text":"Was ist 2 + 2?"}` | Eingabe beantworten |
| `model-summary -` | `model_summary` | `{"text":"Der Zug kommt um 8 Uhr an."}` | Text zusammenfassen |
| `ui-routes` | `ui_routes` | `{}` | Verfügbare Menüs ermitteln |
| `ui-current` | `ui_current` | `{}` | Aktuelle Ansicht prüfen |
| `ui-navigate ROUTE` | `ui_navigate` | `{"route":"models"}` | Eine gültige Route wählen. Für DNA z. B. `dashboard` verwenden |
| `ui-back` | `ui_back` | `{}` | Eine Ebene zurückgehen |

`schema` beschreibt die acht gemeinsamen Werkzeuge. `schema model-summary` beschreibt einen einzelnen Aufruf. `commands`, `schema NAME` und `call NAME` bleiben für die jeweiligen Fachbefehle verfügbar. Die vollständige MCP-Liste liefert `tools/list`. Die App kann weiterhin eigene Namen, Freigaben und Ergebnisformen für Fachbefehle verwenden.

### Navigation

- Bei `session` gilt der Zustand für einen laufenden MCP- oder JSON-Prozess. Ein einzelner CLI-Aufruf beginnt eine neue Sitzung. Das betrifft LLM Autotune Bot und Phi Silica RTX. Ein separates Windows-Fenster wird dabei nicht gesteuert.
- Bei `desktop` stellt DNA die Anfrage an den bestehenden, lokal authentifizierten Dienst. Bei `status="queued"` die `eventId` aufbewahren. Erst `ui-current` mit passender ID und `status="applied"` unter `events` bestätigt die Ausführung. Die Liste enthält die letzten 20 Ereignisse. Ein fehlender Eintrag bestätigt keine Ausführung. `ui-back` schließt zuerst offene Dialoge. Die Profilauswahl bleibt erhalten.

## Drei MCP-Server im selben Client

Je Projekt den obigen Startbefehl mit `mcp-config --namespaced` anstelle von `capabilities` ausführen. Die drei Einträge aus `mcpServers` im Client zusammenführen. Die erzeugten lokalen Pfade müssen auf dem Zielrechner gültig sein. Die optionalen Präfixe betreffen nur v1. Bei getrennten Clients genügt `mcp-config`.

| Server | Erkennung mit Präfix | Beispiel |
|---|---|---|
| llm | `llm__capabilities` | `llm__model_answer` |
| phi | `phi__capabilities` | `phi__model_answer` |
| dna-workbench | `dna__capabilities` | `dna__model_answer` |

Nach der MCP-Initialisierung die tatsächlich angebotenen Namen aus `tools/list` lesen. Der Server mit `mcp-config --namespaced` erhält die Umgebungsvariable `<APP>_V1_NAMESPACED=1`. Die unpräfixierten Standardnamen stehen in diesem Modus für v1 nicht parallel zur Verfügung.

```json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"llm__model_summary","arguments":{"text":"Die Probe beginnt um 9 Uhr."}}}
```

Im Modus `json` für alle drei Programme dieselbe Nachricht senden. Je Zeile ist genau eine Nachricht vorgesehen.

```json
{"jsonrpc":"2.0","id":2,"method":"command.execute","params":{"command":"model-summary","arguments":{"text":"Die Probe beginnt um 9 Uhr."}}}
```

## Lokale Inferenz freigeben

Ein vertrauenswürdiger, OpenAI-kompatibler lokaler Server kann alle drei Apps versorgen. Beispiel für den vom LLM Autotune Bot gestarteten Modellserver mit Alias `autotune`. Die Umgebungsvariablen am jeweiligen CLI- oder MCP-Prozess setzen. In der Konfiguration des MCP-Clients die zusätzlichen Werte mit dem erzeugten `env` zusammenführen. Vorhandene Freigaben nur gezielt erweitern.

| App | Port | Optionaler Modellname | Freigabe für MCP und JSON-RPC |
|---|---|---|---|
| LLM | `LLM_V1_MODEL_PORT` | `LLM_V1_MODEL_NAME` | `LLM_ALLOW` |
| Phi | `PHI_V1_MODEL_PORT` | `PHI_V1_MODEL_NAME` | `PHI_ALLOW` |
| DNA | `DNA_V1_MODEL_PORT` | `DNA_V1_MODEL_NAME` | `DNA_ALLOW` |

```powershell
$env:PHI_V1_MODEL_PORT = '8080'
$env:PHI_V1_MODEL_NAME = 'autotune'
$env:PHI_ALLOW = 'model-answer,model-summary'
python agent.py model-list
'Der Zug kommt um 8 Uhr an.' | python agent.py model-summary -
```

Die CLI liest bei `-` UTF-8 bis zum Dateiende. Texte dürfen höchstens 32.000 Zeichen lang sein. Für interaktive lokale CLI-Aufrufe genügt der explizit gesetzte Port. Für die beiden Textbefehle über MCP und JSON-RPC muss der Host außerdem die jeweilige CLI-Aktion in der kommagetrennten Freigabeliste erlauben. Nur vertrauenswürdige Clients freigeben. Die v1-Freigaben gelten ausschließlich für diesen Textzugang. Bestehende Fachbefehle behalten ihre eigenen Bestätigungen.

Die Modellverbindung geht ausschließlich an `127.0.0.1` auf Port 1024 bis 65535. Sie verwendet `GET /v1/models` und `POST /v1/chat/completions` ohne Proxy, Weiterleitung oder Zugangsdaten. Der Host bestimmt den Port und den Modellnamen. Der Adapter öffnet keinen eigenen Netzwerkport. Prüfen, ob der Modellserver Eingaben protokolliert oder weiterleitet. Anfragen enthalten den expliziten Text und bei Zusammenfassungen eine feste Anweisung. Es werden keine Profile, Dateien oder Arbeitsspeicherinhalte angehängt. Modellausgaben sind Daten und werden nie als Befehle ausgeführt.

Ohne konfigurierten Port liefert `model-list` eine leere Liste mit `configured=false`. Die native Festplattensuche und die Online-Suche sind separate Funktionen. Die gemeinsamen Befehle installieren keine Modelle.

## Antworten und Fehler

CLI-Standardausgabe, MCP-`structuredContent` und JSON-RPC-`result` enthalten dasselbe fachliche Objekt. Beispielantworten mit Testdaten sind unten aufgeführt. Die CLI endet mit 0 bei Erfolg und 1 bei einem v1-Aktionsfehler. MCP setzt bei einem solchen Fehler `isError=true`. Transportfehler folgen dem jeweiligen Protokoll.

```json
{"ok":true,"result":{"model":"autotune","text":"Ankunft um 8 Uhr."},"error":null}
```
```json
{"ok":false,"result":null,"error":"Action disabled by host","errorCode":"NOT_ALLOWED"}
```

| Fehlercode | Behandlung |
|---|---|
| `INVALID_ARGUMENTS` | Eingabe mit dem Schema vergleichen |
| `NOT_ALLOWED` | Freigabe des Hosts beachten und den Auftrag anhalten |
| `MODEL_NOT_CONFIGURED`, `INVALID_CONFIGURATION` | Modellport im Host prüfen |
| `MODEL_UNAVAILABLE`, `MODEL_HTTP_ERROR`, `INVALID_MODEL_RESPONSE` | Server, Modellnamen und Antwortformat prüfen. Die maximale Antwortgröße beträgt 1 MiB |
| `APP_NOT_RUNNING`, `NO_GUI`, `UI_UNAVAILABLE` | Desktopstatus prüfen. Weitere lokale Dienstfehler behalten ihren eigenen Code |

## Kompatibilität prüfen

Neue Anwendungen können den Vertrag unabhängig von der Programmiersprache übernehmen. Nur implementierte Aktionen ankündigen, Pflichtfelder und Fehlercodes erhalten und zusätzliche Fachbefehle getrennt registrieren. Mit synthetischen Daten die Gleichheit der CLI- und MCP-Ergebnisse, verweigerte Anfragen, Navigation und die Eindeutigkeit der Namen im Verbund prüfen. Die Tests in `test_app_control_v1.py` starten lokale Prozesse und einen kurzlebigen Testserver. Sie benötigen weder Modellgewichte noch ein Benutzerprofil.

## Lokale GPU-Koordination

Für einen verwalteten Host vor dem Start `APP_CONTROL_GPU_POLICY=managed` und `LLM_V1_MODEL_PORT=8091` setzen. Port 8091 aktiviert den Schutz auch allein. `LLM_V1_MODEL_NAME` weglassen oder auf `auto` setzen. Der Textadapter nutzt ausschließlich Loopback und sendet keine Anmeldedaten. Bei einem anderen Alias meldet er `MODEL_UNAVAILABLE`, bei einem anderen Port im verwalteten Betrieb `INVALID_CONFIGURATION`. Ohne Port bleibt der Textadapter deaktiviert. HTTP 429 ergibt `MODEL_BUSY`, 503 ergibt `MODEL_UNAVAILABLE`. Keine automatische Wiederholung, Weiterleitung oder Umleitung auf 8080. Die bestehende Freigabe für Text bleibt erforderlich.

Ohne diese Konfiguration gilt der eigenständige Betrieb. Eine freie Speicheranzeige erteilt keine Reservierung. Solange der Orchestrator keine bestätigten externen Reservierungen anbietet, bleibt direkte GPU-Arbeit in den unten genannten Pfaden im verwalteten Betrieb gesperrt. Die Einstellung ist eine lokale Vorsichtsmaßnahme und greift nur in teilnehmenden Prozessen.
Betroffen sind lokale Messungen, GEMM, ComfyUI-Messaufträge und Profilstarts. Im eigenständigen Betrieb sperrt der Bot konkurrierende Messläufe desselben Benutzers. Ein fremder llama-server mit unbekanntem Arbeitszustand blockiert den Start auch im Leerlauf.

## Funktionsverzeichnis

[FEATURES.md](FEATURES.md) ordnet CLI-Befehle den MCP-Namen zu. Im Projektordner liefert
`python scripts/Build-FeatureInventory.py --search ui-back` die passenden Einträge mit Eingabeschema.
`--json` gibt das gesamte Inventar aus. Ohne Argumente entsteht `quality-reports/feature-inventory.json`.
`--check` vergleicht die Dokumentation einschließlich der Schemata mit dem Quellstand.
Die Registrierung allein bestätigt weder Verfügbarkeit noch Berechtigung oder erfolgreiche Ausführung.

## Windows-EXE

`LLM Autotune Bot.exe` startet die grafische Anwendung. Unter Windows 11 x64 benötigt die EXE keine separat installierte Python-Laufzeit. Die Dateien werden beim Start temporär entpackt. Das erste Öffnen kann einige Sekunden dauern.

Für Agenten denselben EXE-Pfad mit den Argumenten `["--cli", "mcp"]` über Standardeingabe und Standardausgabe verwenden. Der Aufruf `--cli mcp-config --namespaced` gibt die Konfiguration dieses Standorts aus. Bei Umzug neu erzeugen. `--cli json` verarbeitet JSON-RPC pro Zeile. `--cli commands` zeigt die app-spezifischen Werkzeuge. `--cli capabilities` zeigt die gemeinsamen Befehle. Navigation gilt für die Steuersitzung. Eine geöffnete grafische Sitzung bleibt unabhängig.

```powershell
$app = Join-Path $PWD 'LLM Autotune Bot.exe'
& $app --cli capabilities | Out-String
& $app --cli schema ui-back | Out-String
& $app --cli mcp-config --namespaced | Out-String
```

### Funktionen im Modellstudio 1.1.8

Die lokale Oberfläche nutzt den Standardbrowser und einen zufälligen Loopback-Port. Die EXE verwendet den vorhandenen Standardordner unter Programs/llm-autotune-bot/llm-lab, falls vorhanden. Andernfalls liegt der neue Arbeitsordner unter %LOCALAPPDATA%/App-Verbund/LLM/llm-lab. LLM_LAB_HOME hat Vorrang. Für bestehende eigene Ordner LLM_MODEL_HOME, LLAMA_SERVER und LLM_SSDIAG_REPORT am Host setzen. Der lokale CLI-Befehl studio.configure akzeptiert models, server und report. Der Serverpfad sowie der Bericht gelten nur im laufenden Prozess. Die Wahl eines Programms bleibt dem lokalen Host vorbehalten.

| Bereich | Befehle hinter `--cli call` |
| --- | --- |
| Bestand und Online-Suche | `models.local`, `models.search`, `models.download` |
| GPU und Geräte-ID | `gpu.scan`, `gpu.releases` |
| Tuning, Messungen und A/B | `benchmark.run`, `benchmark.list`, `benchmark.read`, `benchmark.compare` |
| Empfehlungen und Server | `models.recommend`, `models.launch` |
| Einrichtung | `studio.status`, `studio.configure`, `env.list`, `env.probe`, `env.install` |

Unter Einrichtung zuerst nach Umgebungen suchen. Diese Suche liest Paketnamen aus bekannten Ordnern, ohne gefundene Interpreter zu starten. Zusätzliche Pfade über APP_CONTROL_ENV_DIRS mit Semikolon als Trennzeichen hinzufügen. Der manuelle Pfad muss auf eine vertrauenswürdige python.exe zeigen. Die Prüfung startet dort PyTorch und prüft CUDA-Laufzeit, Gerät, UUID und eine kleine FP16-Multiplikation mit FP32-Ausgabe. Die GUI merkt sich die Freigabe für die Sitzung. Vor dem Benchmark wird die Gerätezuordnung erneut geprüft. Die Prüfung ist kein Benchmark.

env.install erstellt nach Freigabe einen getrennten Windows-x64-Ordner mit uv, Python 3.12.14 und PyTorch 2.9.1+cu128. Die Downloads stammen von PyPI, Astral und PyTorch. Die Wheels sind per SHA-256 gebunden. Die Einrichtung verlangt 12 GiB freien Speicher und einen kompatiblen NVIDIA-Treiber. Eine CPU-Version genügt für diese Messung nicht. Bei bestehenden Profilen env.probe verwenden. Für getrennte CLI-Läufe APP_CONTROL_TORCH_PYTHON auf den vollständigen Interpreterpfad oder auf managed setzen. In einer MCP-Sitzung aktiviert env.probe mit profile=managed das gemeinsame Profil nach erfolgreicher Prüfung. Schreibende und messende Aktionen erfordern confirm=true und für entfernte Aufrufe einen passenden Eintrag in LLM_ALLOW. Keine automatische Umgehung einer GPU-Sperre.

GGUF-Tests mit llama.cpp und ComfyUI verwenden eigene Laufzeiten. Die Auswahl eines Torch-Profils verändert sie nicht.

### Build

Die in desktop/dependencies.json aufgeführten Dateien gemäß URL in einem separaten Abhängigkeitsordner unter den angegebenen Dateinamen ablegen. Bei PyPI-Metadaten das dort verlinkte Wheel mit exakt dem angegebenen Namen und SHA-256 verwenden. Unter Linux x64 mit Python 3.12 `python desktop/build.py /pfad/zu/deps /pfad/zum/leeren/buildordner` aufrufen. Die GUI-EXE entsteht im Buildordner. Laufzeiten, Quellcode und Werkzeuge bleiben lokal. Die Buildprüfung ersetzt keine Authenticode-Signatur.
Für LLM Go 1.24.5 aus dem gebundenen Archiv entpacken und bin in PATH aufnehmen.

## Gemeinsame Laufzeitprofile

`capabilities` liefert unter `runtimeProfiles` die gemeinsame Profilkennung, den lokalen Installationshinweis und die erforderliche Geräteprüfung. Der Windows-Standardpfad ist `%LOCALAPPDATA%\App-Verbund\Envs`. APP_CONTROL_ENV_HOME kann für alle drei Apps denselben privaten Ordner festlegen. Versionswechsel erhalten eigene Unterordner. Bestehende Umgebungen werden weder verändert noch automatisch gelöscht. Nur der LLM-Matrixtest führt PyTorch in einem eigenen Prozess aus. Phi und DNA melden das Profil und behalten ihre spezialisierten Laufzeiten. Die GPU-Belegung unterliegt unabhängig davon der vorhandenen Ressourcenrichtlinie.


## Matrix-Effekt

Unter Einrichtung → Darstellung schaltet der Benutzer den Hintergrund um. Bei laufenden Studioaufträgen pausiert der Effekt. Die Auswahl liegt separat vom Modellpfad im Arbeitsordner.

`--cli call appearance.matrix` liest die gespeicherte Auswahl. `--cli call appearance.matrix-set` mit `{"enabled":false,"confirm":true}` deaktiviert sie für den nächsten Start. Für MCP zusätzlich die Aktion appearance.matrix-set am Host freigeben. Laufende Fenster haben ihre eigene Sitzung.

Bei reduzierter Bewegung bleibt das Muster statisch. Bei ausgeschalteter Option ist der dunkle Hintergrund schwarz. Die Anzahl der Zeichen richtet sich nach der Fensterfläche.

### Einstellungen → Update

**Nach Updates suchen** fragt die neueste stabile GitHub-Version des eigenen Projekts ab. Angezeigt werden die laufende Version, die Onlineversion und bei einem geeigneten Paket die Downloadgröße. Eine fehlgeschlagene Abfrage ist kein Nachweis für Aktualität. Die Prüfung installiert nichts. **Update installieren** lädt nach Bestätigung den passenden Windows-x64-Updater selbst herunter und öffnet ihn nach der Prüfung. Keine Dateiauswahl. Die separate Updater-EXE bleibt für Neuinstallation, manuelle Updates und Verknüpfungen verfügbar. Eine portable App wird im Programmordner installiert. Die portable Ausgangsdatei bleibt erhalten.

| Aufruf nach `--cli call` | MCP | Eingaben |
| --- | --- | --- |
| `app.update.status` | `llm_app__update__status` | `{}` lokal |
| `app.update.check` | `llm_app__update__check` | `{}` online, nur stabil |
| `app.update.install` | `llm_app__update__install` | `target` und `review_id` aus der Prüfung, `confirmed:true` |

Nur bei `available:true` fortsetzen. MCP benötigt für die Installation zusätzlich `LLM_ALLOW` mit dem Eintrag `app.update.install`. Vor dem Download wird dasselbe Angebot erneut geprüft. Der Zustand `handoff` bestätigt den Prozessstart. Erst der Updater meldet den Installationsabschluss. Andere offene Instanzen vorher schließen. Nach dem Update die installierte EXE starten und ihre Version prüfen.

Quelle ist `https://api.github.com/repos/oktay-du/llm-autotune-bot/releases/latest`. Unterstützt wird genau ein hochgeladenes Asset `llm-<Version>-Matrix-Updater-<Updater-Version>-win-x64.exe` (auch ohne `Matrix-`) mit SHA-256-Digest, Größenangabe und projektspezifisch signiertem AV-WIN64-1-Anhang. Der Download aus dem eigenen GitHub-Release wird unter dem lokalen Benutzerprofil zwischengespeichert. Keine Ausführung von Skripten oder fremden URLs. Vor dem Start werden Signatur, Version, App und Hash geprüft. Die Windows-EXE enthält die Prüfbibliothek. Beim direkten Python-Start ist für die Signaturprüfung zusätzlich `cryptography` erforderlich. Die Paketsignatur ist unabhängig von Windows Authenticode.

### Optionale Fenstersteuerung

Bei LLM und Phi aktiviert `APP_CONTROL_NAVIGATION=desktop` die lokale Steuerung. App und Client im selben Benutzerkonto mit dieser Einstellung starten. Pro App ist ein aktives Fenster vorgesehen. Erst den Status mit `ui-current` prüfen. Ein Navigationsauftrag mit `queued` ist vorgemerkt. Der Eintrag `applied` mit derselben Ereignis-ID bestätigt die Ausführung. Bei fehlendem Fenster werden keine Aktionen ausgelöst. Ohne die Variable bleibt der Zustand in der Steuerungssitzung.

Unter Einstellungen bleiben eigene Funktionen verfügbar. Die gemeinsamen Bereiche Darstellung, Barrierefreiheit, Update und Info erscheinen in derselben Reihenfolge im Hauptfenster. `appearance.accessibility` liest die lokalen Vorgaben. `appearance.accessibility-set` speichert `zoom` (100 bis 200 in 25er-Schritten), `contrast` und `reduce` für den nächsten Start. Änderungen über die Oberfläche wirken direkt. Installationsnachweise vergleichen die gestartete EXE mit dem lokalen Eintrag des Updaters. Diese Prüfung ersetzt keine Signaturprüfung.

## Interface language

Settings → General → Language saves the choice for this app. English is the default. German (de), Turkish (tr) and Arabic (ar, right to left) are available offline. Use `appearance.language` to read the current setting or `appearance.language-set` with `{"language":"tr","confirm":true}` to set it for the next launch. Machine identifiers, model output, technical logs and transcription settings are independent of the UI language.
