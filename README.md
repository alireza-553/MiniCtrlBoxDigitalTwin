# MiniCtrlBox Digital Twin

Führe dein C++-Projekt in VS Code aus und beobachte direkt, wie dein Programm auf Taster und Schalter reagiert. Du kannst Ampeln steuern, OLED-Ausgaben prüfen und sehen, welcher Task gerade Rechenzeit erhält. Für die Simulation reicht dein Computer.

**[VSIX herunterladen](https://github.com/alireza-553/MiniCtrlBoxDigitalTwin/releases/latest)** · [Installation](#erweiterung-installieren) · [Beispiele](examples/README.md) · [Bedienung](docs/BEDIENUNG.md) · [Begriffslexikon](docs/begriffe/README.md) · [Video](#video-vorschau)

![MiniCtrlBox mit laufender Kreuzungsdemo und über Kabel verbundener Platine](docs/images/modules.png)

[Weitere Ansichten](#vorschau) · [Thread-Anzeige](#welches-beispiel-passt-zu-meiner-übung)

## Was lässt sich simulieren?

Die Tabelle beschreibt den **Entwicklungsstand 0.6.0**. Die ersten acht Zeilen zeigen, was bereits mit **v0.3.32** funktioniert. Für die weiteren Funktionen vergleiche die Spalte **Stand** mit der Versionsnummer unter [Releases](https://github.com/alireza-553/MiniCtrlBoxDigitalTwin/releases/latest). Ist der Download älter, kannst du [diesen Quellstand als VSIX bauen](#entwicklung).

| Bereich | Was du ausprobieren kannst | Stand |
| --- | --- | --- |
| C++ und Arduino | Der Desktop-Compiler übersetzt dein Projekt mit `setup()` und `loop()`. Klassen, Vererbung, virtuelle Methoden, Arrays und Zeiger funktionieren als reguläres C++. | 0.3.32 |
| MiniCtrlBox | Zwei Taster einzeln oder zusammen drücken, lokale LEDs steuern, digitale Ein- und Ausgänge lesen oder setzen. Das OLED zeigt acht Textzeilen mit bis zu 21 Zeichen. Ein Klick vergrößert die Anzeige. | 0.3.32 |
| Kreuzungsmodul | Vier Taster abfragen und Fahrzeug- sowie Fußgängerampeln schalten. **Platine** und **Ampeln** zeigen dieselben Ausgänge. | 0.3.32 |
| SwitchLEDBoard | Acht Kippschalter einlesen und acht LEDs einzeln ansteuern. | 0.3.32 |
| Tastaturmodul | 16 Tasten abfragen, zwei LEDs und den Beeper steuern. | 0.3.32 |
| EEPROM | Projektnamen, Bytes und eigene Datenstrukturen speichern und nach einem Neustart wieder einlesen. | 0.3.32 |
| CAN / TWAI | Nachrichten mit Standard- oder Extended-ID und bis zu acht Datenbytes zwischen Oberfläche und C++-Programm austauschen. | 0.3.32 |
| Threads und Zeitverlauf | Tasks mit Prioritäten starten, Wartezeiten und Unterbrechungen beobachten. Das Zeitraster zeigt auch Leerlauf. Du kannst es anhalten und zwischen 100 ms, 500 ms und 2 s wechseln. | 0.3.32 |
| Modulansicht | Module in schmalen Fenstern untereinander mit Verbindungskabel anzeigen, helles oder dunkles Design und bei Unterstützung Vollbild wählen. | 0.4.0 |
| Task-Steuerung | Prioritäten zur Laufzeit ändern, Tasks pausieren, fortsetzen und löschen. Die Anzeige unterscheidet bereit, aktiv, blockiert, pausiert und beendet. | 0.5.0 |
| Synchronisation | Mutex, binäre und zählende Semaphore sowie FIFO-Warteschlangen verwenden. Beobachte, wer eine Sperre hält und wann eine niedrigere Priorität vorübergehend angehoben wird. | 0.5.0 |
| Deadlocks | Eine Warnung erkennt unbegrenztes Warten auf einen eigenen Mutex oder einen geschlossenen Kreis von Mutex-Abhängigkeiten. | 0.5.0 |
| Signale und Timer | Auf Tasterflanken an GPIO 0 und 3 reagieren, Timeralarme und Software-Timer auslösen, Ereignisbits in Event Groups kombinieren oder Tasks direkt benachrichtigen. | 0.6.0 |
| Zeitscheiben und Starvation | Gleich priorisierte Tasks wechseln nach 1 ms am nächsten Wechselpunkt. Wartet ein bereiter Task mindestens eine Sekunde auf Rechenzeit, erscheint ein Hinweis. | 0.6.0 |
| Speicher | Reservierte Stacks, Queue-Nutzdaten und `pvPortMalloc` im Heap-Modell verfolgen. Die Stack-Anzeige beruht auf Stichproben am PC. | 0.6.0 |

**Grenzen der Simulation**
Der Twin führt dein Programm als lokalen Prozess aus. Er modelliert einen CPU-Kern und ausgewählte Arduino-, MiniCtrlBox- und FreeRTOS-Funktionen. Elektrische Signale, exaktes ESP32-Timing, vollständige Funk- und Netzwerkfunktionen sowie beliebige Hardwarebibliotheken sind damit nicht abgedeckt. Für Messungen am Gerät gibt es das [USB-JTAG-Debugging](docs/HARDWARE_DEBUG.md).

Die [Python-Bibliothek](mcb_digital_twin/mcb_simulation.py) enthält zusätzlich Modelle für Servos, Sensoren und Aktoren. Diese Klassen stehen im C++-Adapter nicht automatisch zur Verfügung.

## Welches Beispiel passt zu meiner Übung?

Öffne nach der [Installation](#erweiterung-installieren) den jeweiligen Projektordner in VS Code und wähle **Digital Twin → Projekt laden und starten**.

| Projektordner | Erste Aufgabe |
| --- | --- |
| [module-demo](examples/module-demo) | Drücke beide Taster zusammen, um zwischen Kreuzung, SwitchLEDBoard, Thread-Blinker und dem OLED-Spiel Gleis-Sprung zu wechseln. |
| [kreuzungsmodul](examples/kreuzungsmodul) | Verbinde das Kreuzungsmodul und vergleiche die Platinen- und Straßenansicht. |
| [switch-led-board](examples/switch-led-board) | Verbinde das SwitchLEDBoard und ändere die Schalterstellungen. |
| [freertos](examples/freertos) · ab 0.5.0 | Öffne **Thread-Prioritäten** und beobachte, wie der Sensor vorübergehend Priorität 4 erbt. |
| [freertos-signale](examples/freertos-signale) · ab 0.6.0 | Verbinde die Kreuzung. Drücke die linke Taste der MiniCtrlBox und beobachte, wie Timer und Taste gemeinsam GPIO 1 schalten. |

<details>
<summary><strong>Thread-Anzeige aus dem Signalbeispiel ansehen</strong></summary>

![Zeitverlauf mit Leerlauf, Speicherwerten und vier Tasks im Signalbeispiel](docs/images/freertos-signale.png)

Der Timer hat bereits das Bit `0x2` gesetzt. Sobald du die linke Taste drückst, kommt das Bit `0x1` hinzu. Damit ist die Maske `0x3` vollständig und der Task **Ausgabe** kann weiterlaufen. Die [FreeRTOS-Anleitung](docs/FREERTOS.md) erklärt den Ablauf und die Grenzen der Messwerte.

</details>

## Voraussetzungen

- VS Code ab **1.85**.
- Python 3, erreichbar über `python` oder `python3`. Zusätzliche Python-Pakete sind nicht erforderlich.
- Für C++-Projekte: **Visual Studio C++-Buildtools** unter Windows oder `g++`/`clang++`.
- Ein MiniCtrlBox-Projekt mit `src/main.cpp`, das die vom Desktop-Adapter unterstützten Hardwarefunktionen verwendet.

Eine physische MiniCtrlBox ist nicht erforderlich. Der Python-Simulator ist in der Erweiterung enthalten; das Repository muss zur Benutzung nicht geklont werden.

## Erweiterung installieren

![Installation: VSIX herunterladen, Erweiterungsansicht öffnen, aus VSIX installieren und Projekt öffnen](docs/images/install.svg)

1. Die [aktuelle Release-Seite](https://github.com/alireza-553/MiniCtrlBoxDigitalTwin/releases/latest) öffnen und unter **Assets** die Datei mit der Endung **`.vsix`** herunterladen.
2. In VS Code mit **Strg+Umschalt+X** die Erweiterungsansicht öffnen.
3. Oben im Menü **… → Install from VSIX… / Aus VSIX installieren…** auswählen.
4. Die heruntergeladene VSIX-Datei auswählen. Falls VS Code dazu auffordert, das Fenster neu laden.
5. Über **Datei → Ordner öffnen…** deinen MiniCtrlBox-Projektordner öffnen.

Unter Windows in den VS-Code-Einstellungen nach **`mcbDigitalTwin.pythonPath`** suchen und bei Bedarf `python` oder den [vollständigen Pfad](docs/begriffe/README.md#pfad) zur `python.exe` eintragen. Mit `python --version` im Terminal die Installation prüfen.

Bei einem Update die neue VSIX installieren und das VS-Code-Fenster neu laden. Einen bereits laufenden Twin über **Digital Twin beenden** stoppen und danach erneut starten, damit auch der mitgelieferte Simulator aktualisiert ist.

## Video-Vorschau

https://github.com/user-attachments/assets/defb69f0-f3be-4bbc-99f0-ca96187b06a0

**Ca. 2:02 Minuten · mit ruhiger Hintergrundmusik.** Die Videoanleitung zeigt die Installation über das Erweiterungsmenü, Projektstart und Bedienung, Debuggen im Digital Twin sowie echtes USB-Hardware-Debugging am ESP32-C3.

**0:00 Installation** · **0:20 Projektstart und Tasterbedienung** · **0:48 Digital-Twin-Debugging** · **1:08 Modulübersicht** · **1:46 Hardware-Debugging**. Der Bedienungsabschnitt zeigt das laufende C++-Übungsprogramm: Modul verbinden, mit dem rechten Taster die Ampelphase wechseln und links ausschalten. Der Debugablauf zeigt Haltepunkt, lokale Variable, F10, F5 und Beenden. Die zusätzliche Modulübersicht enthält gekennzeichnete illustrative Beispielzustände; der Hardware-Abschnitt echte aufgenommene Debug-Haltepunkte am ESP32-C3. Die Musik wurde eigens für diese Vorschau synthetisch erzeugt; es gibt keinen gesprochenen Kommentar.

[MP4-Video herunterladen](docs/videos/minictrlbox-digital-twin.mp4?raw=true)

## Projektpräsentation

Funktionen, Entwicklung und Debugging-Erfahrungen des MiniCtrlBox Digital Twin – Stand **19.11.2026 / v0.3.19**. Die Folien enthalten direkte PR-Belege und unterscheiden umgesetzte Korrekturen von noch offenen Prüfungen. Zukunftsideen sind als Vorschläge gekennzeichnet.

<details>
<summary><strong>Projektpräsentation anzeigen – 24 Folien</strong></summary>

Die Folien stehen zum Scrollen untereinander. Ein Klick auf ein Bild öffnet seine größere Ansicht.

[PDF ansehen](docs/praesentation/MiniCtrlBox_Digital_Twin.pdf) · [PowerPoint herunterladen](docs/praesentation/MiniCtrlBox_Digital_Twin.pptx?raw=true)

**Folie 01 · MiniCtrlBox Digital Twin**

![Folie 01: MiniCtrlBox Digital Twin](docs/praesentation/folie-01.jpg)

**Folie 02 · C++ wird verständlicher, wenn man es sieht.**

![Folie 02: C++ wird verständlicher, wenn man es sieht.](docs/praesentation/folie-02.jpg)

**Folie 03 · Ein C++-Projekt verbindet drei Bausteine.**

![Folie 03: Ein C++-Projekt verbindet drei Bausteine.](docs/praesentation/folie-03.jpg)

**Folie 04 · Vom Projektordner zur laufenden Simulation.**

![Folie 04: Vom Projektordner zur laufenden Simulation.](docs/praesentation/folie-04.jpg)

**Folie 05 · Drei Erweiterungen machen Übungen anschaulich.**

![Folie 05: Drei Erweiterungen machen Übungen anschaulich.](docs/praesentation/folie-05.jpg)

**Folie 06 · Zwei Ansichten zeigen dieselben Ausgänge.**

![Folie 06: Zwei Ansichten zeigen dieselben Ausgänge.](docs/praesentation/folie-06.jpg)

**Folie 07 · Zwei Wege zum Haltepunkt – mit klarer Trennung.**

![Folie 07: Zwei Wege zum Haltepunkt – mit klarer Trennung.](docs/praesentation/folie-07.jpg)

**Folie 08 · Der Debugger musste vor setup() wirklich bereit sein.**

![Folie 08: Der Debugger musste vor setup() wirklich bereit sein.](docs/praesentation/folie-08.jpg)

**Folie 09 · Ein Watchdog-Interrupt erklärte den untersuchten Fehler.**

![Folie 09: Ein Watchdog-Interrupt erklärte den untersuchten Fehler.](docs/praesentation/folie-09.jpg)

**Folie 10 · Der Rücksprung blieb trotz Skip-Regel sichtbar.**

![Folie 10: Der Rücksprung blieb trotz Skip-Regel sichtbar.](docs/praesentation/folie-10.jpg)

**Folie 11 · F11 sollte beim ersten Druck in die Funktion springen.**

![Folie 11: F11 sollte beim ersten Druck in die Funktion springen.](docs/praesentation/folie-11.jpg)

**Folie 12 · Der markierte Quelltext war nicht immer eindeutig.**

![Folie 12: Der markierte Quelltext war nicht immer eindeutig.](docs/praesentation/folie-12.jpg)

**Folie 13 · Hardware-Debugging brauchte gezielte Diagnose.**

![Folie 13: Hardware-Debugging brauchte gezielte Diagnose.](docs/praesentation/folie-13.jpg)

**Folie 14 · Die Linux-GDB-Auswahl ist korrigiert und geprüft.**

![Folie 14: Die Linux-GDB-Auswahl ist korrigiert und geprüft.](docs/praesentation/folie-14.jpg)

**Folie 15 · Viele Globals erschwerten die Variablensuche.**

![Folie 15: Viele Globals erschwerten die Variablensuche.](docs/praesentation/folie-15.jpg)

**Folie 16 · Kurzes Blinken brauchte schnellere Zustandsupdates.**

![Folie 16: Kurzes Blinken brauchte schnellere Zustandsupdates.](docs/praesentation/folie-16.jpg)

**Folie 17 · Mehrere Fenster brauchen getrennte Simulatoren.**

![Folie 17: Mehrere Fenster brauchen getrennte Simulatoren.](docs/praesentation/folie-17.jpg)

**Folie 18 · Änderungen werden lokal geprüft und versioniert.**

![Folie 18: Änderungen werden lokal geprüft und versioniert.](docs/praesentation/folie-18.jpg)

**Folie 19 · Auch Speicher, Bus und Tasks werden modelliert.**

![Folie 19: Auch Speicher, Bus und Tasks werden modelliert.](docs/praesentation/folie-19.jpg)

**Folie 20 · Simulation braucht ergänzende Hardwaretests.**

![Folie 20: Simulation braucht ergänzende Hardwaretests.](docs/praesentation/folie-20.jpg)

**Folie 21 · Die nächsten Schritte könnten das Lernen noch leichter machen.**

![Folie 21: Die nächsten Schritte könnten das Lernen noch leichter machen.](docs/praesentation/folie-21.jpg)

**Folie 22 · Code verstehen. Fehler finden. Hardware vorbereiten.**

![Folie 22: Code verstehen. Fehler finden. Hardware vorbereiten.](docs/praesentation/folie-22.jpg)

**Folie 23 · Ein erfolgreicher Build ist noch kein Hardwaretest.**

![Folie 23: Ein erfolgreicher Build ist noch kein Hardwaretest.](docs/praesentation/folie-23.jpg)

**Folie 24 · Projektquellen und Einordnung der Bilder.**

![Folie 24: Projektquellen und Einordnung der Bilder.](docs/praesentation/folie-24.jpg)
</details>

## Vorschau

Die Aufnahmen zeigen Version 0.6.0. Wähle eine Erweiterung aus, um sie mit der MiniCtrlBox zu verbinden. Ein erneuter Klick trennt sie. Wegen der gemeinsamen I²C-Adresse lässt sich jeweils eine Erweiterung anschließen.

### Kreuzungsmodul in der Straßenansicht

Mit **Platine / Ampeln** wechselst du die Darstellung. Die Ampeln zeigen die Ausgänge des [Kreuzungsprogramms](examples/kreuzungsmodul). Über das Sonnensymbol wechselst du zum hellen Design.

![Laufende Kreuzungsdemo mit Fahrzeug- und Fußgängerampeln im hellen Design](docs/images/traffic.png)

<details>
<summary><strong>SwitchLEDBoard mit laufendem Beispiel anzeigen</strong></summary>

![MiniCtrlBox mit acht Kippschaltern und der LED-Reihe des SwitchLEDBoards](docs/images/switch-led-board.png)

Öffne das [SwitchLEDBoard-Beispiel](examples/switch-led-board) und betätige die Kippschalter.

</details>

<details>
<summary><strong>Tastaturmodul anzeigen</strong></summary>

![Angeschlossenes Tastaturmodul mit 16 Tasten, zwei LEDs und Beeper](docs/images/tastatur.png)

Hier ist noch kein Programm aktiv. Dein C++-Programm kann mit `CKeyPad` die Tasten auslesen und LEDs sowie Beeper ansteuern.

</details>

## Projekt laden und starten

### Hinweise auf neue Versionen

Die Erweiterung prüft etwa 15 Sekunden nach jedem VS-Code-Start, auch wenn die letzte Prüfung weniger als 24 Stunden zurückliegt. Solange das Fenster geöffnet bleibt, prüft sie danach einmal täglich. Ist das Release neuer als die installierte Version, erscheint zuerst ein Hinweis: **Herunterladen und installieren**, **Release ansehen** oder **Später**. Vor der Zustimmung wird kein VSIX heruntergeladen oder installiert. GitHub-Anmeldung und Zugriffstoken sind dafür nicht nötig.

Über **Werkzeuge → Nach Updates suchen** lässt sich die Prüfung jederzeit auslösen. Mit der Einstellung `mcbDigitalTwin.checkForUpdates` kann die automatische Prüfung ausgeschaltet werden. Netzwerkprobleme bei der Hintergrundprüfung stehen nur in der Ausgabe; bei manueller Prüfung werden Fehler angezeigt.

Vor der Installation werden Dateigröße und SHA256-Prüfsumme des Release-Pakets geprüft. Während einer laufenden Debugsitzung wird kein Update installiert. Nach erfolgreicher Installation kannst du **Fenster neu laden** wählen. Ein von dieser Erweiterung gestarteter Twin wird beim Neuladen beendet und muss anschließend erneut gestartet werden.

### Projekt starten

1. Den C++-Projektordner in VS Code öffnen. Bei mehreren Workspace-Ordnern eine Datei des gewünschten Projekts aktivieren.
2. Links das **MiniCtrlBox-Symbol** öffnen und **Digital Twin → Projekt laden und starten** wählen. Alternativ das **Upload-Symbol unten neben „MCB Digital Twin“** oder oben in der Steuerungsansicht anklicken.
3. Die Erweiterung speichert geänderte Dateien dieses Projekts, startet den Simulator, baut den C++-Code und startet das Anwenderprogramm. Die Oberfläche öffnet sich in VS Code.
4. In der kompakten Geräteauswahl die gewünschte Erweiterung anklicken, etwa **Kreuzungsmodul** oder **SwitchLEDBoard**. Der Status **Verbunden** bestätigt die Kopplung. Ein erneuter Klick trennt sie.
5. Am Kreuzungsmodul über **Platine / Ampeln** die Darstellung wechseln. Lichtzustände kommen ausschließlich aus deinem Programm.
6. Das **OLED anklicken** oder mit Enter öffnen, um den Inhalt groß zu lesen. Mit **Schließen** oder Escape zurückkehren.
7. Unter **Einstellungen → MiniCtrlBox** den Projektpfad ansehen und das **Programm starten / stoppen**. **Digital Twin → Digital Twin beenden** in der Erweiterung beendet den von ihr gestarteten Simulator.

Die orangefarbenen Taster sind Programmeingänge. Ihre Wirkung hängt vom C++-Programm ab. Es gibt keine manuelle Ampel-Phasensteuerung.

### Beispiel: Ueb_2.7.3.4

Mit dem geprüften Übungsprogramm startet die erste Fahrzeugampel rot. Der linke Taster an der MiniCtrlBox schaltet sie aus/ein, der rechte wechselt die Phase. Die zweite Fahrzeugampel und beide Fußgängerampeln bleiben dunkel, solange das Programm sie nicht ansteuert.

## C++ mit Haltepunkten debuggen (ab Version 0.2.0)

Die [aktuelle veröffentlichte Erweiterung](https://github.com/alireza-553/MiniCtrlBoxDigitalTwin/releases/latest) enthält die Debug-Anbindung. Das Paket über **Aus VSIX installieren…** installieren und das VS-Code-Fenster neu laden. Einen bereits laufenden alten Twin zuerst stoppen.

Voraussetzung ist zusätzlich die Microsoft-Erweiterung **C/C++** (`ms-vscode.cpptools`). Unter Windows wird bei einem [Build](docs/begriffe/README.md#build) mit MSVC der Visual-Studio-Debugger verwendet. Bei einem Build mit `g++`/`clang++` muss [GDB](docs/begriffe/README.md#gdb-openocd) im PATH liegen; die Erweiterung verbindet sich dann über GDB.

Das Betriebssystem muss das Anfügen an den Prozess erlauben. Insbesondere Linux kann GDB-Attach über seine `ptrace`-Richtlinie einschränken; die Erweiterung verändert diese Sicherheitseinstellungen nicht.

1. Deinen C++-Projektordner öffnen und eine Quelldatei auswählen.
2. Mit einem Klick links neben die Zeilennummer oder **F9** einen Haltepunkt in `setup()`, `loop()` oder einer aufgerufenen Funktion setzen.
3. In der MiniCtrlBox-Seitenleiste **Digital Twin → Projekt debuggen** wählen. Das Debug-Symbol steht auch oben in der Steuerungsansicht und unten neben dem Upload-Symbol.
4. Der Twin baut das Projekt mit Debug-Symbolen und ohne Optimierung. Der Debugger verbindet sich, bevor `setup()` ausgeführt wird. Eine eigene `launch.json` ist nicht erforderlich.
5. Am Haltepunkt unter **Ausführen und Debuggen** Variablen, Überwachung und Aufrufliste ansehen. **F10** führt den nächsten Schritt aus, **F11** springt in eine Funktion und **F5** setzt das Programm fort.
6. Mit **Umschalt+F5** die Debugsitzung beenden. Der zugehörige C++-Prozess wird gestoppt und der temporäre Build entfernt.

Am Haltepunkt bleibt die Oberfläche bedienbar und zeigt den zuletzt vollständig übertragenen Zustand. Neue Ausgangswerte erscheinen während `delay()` sowie nach Abschluss von `setup()` oder des jeweiligen `loop()`-Durchlaufs. Einzelschritte aktualisieren daher nicht nach jeder C++-Zeile die Ampeln. Während einer Pause oder Wartezeit werden die aktuellen Taster-/Schalterzustände für den nächsten Durchlauf übernommen; kurze Klicks, die vollständig in der Pause liegen, können nicht als Ereignis ankommen.

Im Debugmodus gibt es keine Zwei-Sekunden-Grenze für Antworten des C++-Programms. Ein blockierendes Programm muss über **Debuggen beenden** oder **Programm stoppen** beendet werden. Der Desktop-Adapter und seine unterstützten Hardwarefunktionen bleiben die Grundlage; dies debuggt keine Firmware auf einer echten ESP32-Platine.

## Echte MiniCtrlBox über USB debuggen (ab 0.3.0)

Die Seitenleiste ist in **Digital Twin**, **Echte Hardware** und **Werkzeuge** gegliedert. Unter **Echte Hardware** findest du **Übertragen und debuggen** sowie **Diagnosebericht speichern**. Die [Treibereinrichtung](docs/begriffe/README.md#treiber) liegt unter **Werkzeuge**. Die Browseransicht bleibt der [Simulator](docs/begriffe/README.md#simulator); eine Live-Spiegelung der echten Hardware ist nicht enthalten.

Voraussetzungen: [PlatformIO IDE](docs/begriffe/README.md#platformio), ein Arduino-Projekt mit `board = esp32-c3-devkitm-1`, genau eine MiniCtrlBox am [nativen USB-Anschluss](docs/begriffe/README.md#usb-jtag) und ein funktionierender USB-JTAG-Treiber. Unterstützt wird ESP32-C3 ab Revision 0.3. Ein USB-UART-Wandler reicht für USB-JTAG nicht aus; GPIO18/19 dürfen nicht anderweitig belegt sein. [Espressifs Anleitung](https://docs.espressif.com/projects/esp-idf/en/latest/esp32c3/api-guides/jtag-debugging/configure-builtin-jtag.html).

1. Den PlatformIO-Projektordner öffnen und die MiniCtrlBox über USB anschließen. Den seriellen Monitor schließen.
2. Zum Debuggen Haltepunkte setzen und **Echte Hardware → Übertragen und debuggen** wählen. Die Erweiterung überträgt den Debug-Build wie beim normalen Upload über den USB-COM-Port. Danach verbindet sie den Debugger per USB-JTAG.
3. Die Erweiterung ergänzt in `platformio.ini` eine eigene Umgebung `mcb-usb-debug-<Projektumgebung>`. Die bestehende Umgebung und ihre Einstellungen bleiben erhalten. Abweichende vorhandene Debug-Umgebungen werden nicht überschrieben.
4. PlatformIO baut den Debug-Build und verbindet sich über USB-JTAG. Die Erweiterung setzt keinen automatischen Start-Haltepunkt. Ist das Board nach der Verbindung angehalten, kannst du mit F5 fortsetzen.
5. Mit Umschalt+F5 die Hardware-Debugsitzung beenden. Das Verhalten des Controllers nach dem Trennen bestimmt PlatformIO/OpenOCD; bei Bedarf die MiniCtrlBox zurücksetzen.

Wenn das Übertragen oder Debuggen fehlschlägt, kannst du unter **Echte Hardware → Diagnosebericht speichern** einen lokalen [TXT-Bericht für die Fehlersuche](docs/HARDWARE_DEBUG.md#diagnosebericht-speichern) erstellen.

Die ergänzte Umgebung erbt die Projektkonfiguration. **Übertragen und debuggen** verwendet einen [Debug-Build](docs/begriffe/README.md#debug-release) mit **`-O0`** (großes O, Ziffer Null) und `-g3 -ggdb3`. Die [Compileroptionen](docs/begriffe/README.md#compileroptionen) schalten die meisten Optimierungen ab und liefern Debug-Informationen. Dadurch lassen sich Einzelschritte besser dem Quellcode zuordnen. Im geprüften `OFF`-Zweig von `setPhase()` führte F10 danach von Zeile **87 → 89 → Aufrufer**, statt irreführend Zeile 67 anzuzeigen. Die normale Uploadumgebung bleibt unverändert; nach einer Änderung ist ein neuer Hardware-Debugstart einschließlich Build und Übertragung nötig.

Die [Optimierungsstufen `-O0`, `-Og`, `-O1` bis `-O3`, `-Os` und `-Ofast`](docs/begriffe/README.md#optimierung) erklärt das Begriffslexikon. Ablauf und geprüfte Grenzen stehen in der [Hardware-Anleitung](docs/HARDWARE_DEBUG.md#zeilenanzeige-bei-switch-und-break).

```ini
[env:mcb-usb-debug-esp32-c3-devkitm-1]
extends = env:esp32-c3-devkitm-1
build_type = debug
debug_build_flags = -O0 -g3 -ggdb3
debug_tool = esp-builtin
debug_load_mode = manual
debug_load_cmds =
debug_init_break =
```

Bei mehreren passenden Umgebungen fragt die Erweiterung nach der gewünschten. Bei mehreren angeschlossenen Espressif-USB-Geräten bitte die übrigen trennen, damit kein anderes Board programmiert wird. Ein anderer PlatformIO-Core ist über `mcbDigitalTwin.platformioPath` wählbar.

<details>
<summary>Treibereinrichtung für andere PCs</summary>


Der digitale Zwilling braucht keinen USB-Treiber. Zum Debuggen der echten Hardware benötigt jeder PC dagegen einen funktionierenden USB-JTAG-Zugriff.

Unter **Windows** prüft die Erweiterung vor dem Hardware-Debugging die JTAG-Schnittstelle. Ist sie bereits korrekt eingerichtet, passiert nichts weiter. Andernfalls lädt die Automatik das feste Espressif-Treiberpaket von `dl.espressif.com`, prüft SHA-256 und die Espressif-Signatur und startet das Windows-Treiberwerkzeug. Die **Windows-Administratorabfrage muss der Nutzer selbst mit „Ja“ bestätigen**. Der Ablauf lässt sich auch mit **USB-JTAG-Treiber einrichten** starten. Internet ist nur nötig, wenn das Paket noch nicht im Cache liegt.

Die Automatik ist über `mcbDigitalTwin.autoInstallJtagDriver` abschaltbar. Abbruch, fehlende Rechte oder fehlgeschlagene Prüfung stoppen den Hardware-Debugstart mit einer Fehlermeldung. Bei nötigem Neustart die MiniCtrlBox neu verbinden bzw. Windows selbst neu starten und erneut versuchen.

Unter **Linux** prüft die Erweiterung den Lese-/Schreibzugriff auf das native USB-JTAG-Gerät. Bei fehlenden Rechten öffnet sie automatisch ein VS-Code-Terminal: Dort die sudo-Passwortabfrage bestätigen, anschließend die MiniCtrlBox abziehen und wieder anschließen. Die Erweiterung prüft bis zu zwei Minuten den Zugriff und setzt danach den Debugstart fort; das Warten ist abbrechbar. Die feste udev-Regel gilt nur für `303a:1001`. Auch **USB-JTAG-Treiber einrichten** startet diese Einrichtung. Unter **macOS** wird normalerweise kein separater USB-JTAG-Treiber benötigt. [Offizielle Treiberanleitung](https://docs.espressif.com/projects/esp-idf/en/latest/esp32c3/api-guides/jtag-debugging/configure-builtin-jtag.html#configure-usb-drivers).

Ab **0.3.15** erkennt die Erweiterung unter Linux und macOS den bekannten alten PlatformIO-GDB mit Abhängigkeit von `libpython2.7.so.1.0`. Sie installiert dann einmalig über PlatformIO den separaten Espressif-RISC-V-GDB `14.2.0+20240403` und verwendet ihn nur für die Hardware-Debugsitzung. Die Projekt-Toolchain und das Arduino-Framework werden nicht aktualisiert; Python 2.7 wird nicht installiert. Internet wird nur für die erstmalige Paketinstallation benötigt. Mit `mcbDigitalTwin.autoInstallGdb = false` lässt sich die Automatik abschalten.

Bei `LIBUSB_ERROR_NOT_FOUND` kann OpenOCD die JTAG-Schnittstelle nicht öffnen. Ein sichtbarer COM-Port allein bestätigt keinen funktionierenden Debugzugriff. Auf dem geprüften PC war der generische Microsoft-WinUSB-Treiber zugeordnet. Nach Installation und Zuordnung des signierten Espressif-Pakets erkannte OpenOCD den RISC-V-Kern des ESP32-C3 erfolgreich. Ein Firmware-Upload war für diesen Verbindungstest nicht nötig.

Die technische Umsetzung und der Ablauf sind in [Hardware-Debugging und Treiberautomatik](docs/HARDWARE_DEBUG.md) beschrieben.

</details>

## Bedienung und Einstellungen

Die [Bedienungsanleitung](docs/BEDIENUNG.md) beschreibt alle Schaltflächen, Voraussetzungen und das Verhalten beim Hardware-Debugging. Das [Begriffslexikon](docs/begriffe/README.md) erklärt die Fachwörter dazu.

| VS-Code-Einstellung | Standard | Zweck |
| --- | --- | --- |
| `mcbDigitalTwin.checkForUpdates` | `true` | Beim Start und danach täglich nach neuen Releases suchen. |
| `mcbDigitalTwin.pythonPath` | `python3` | Python-Befehl oder vollständiger Interpreterpfad. |
| `mcbDigitalTwin.openInsideVSCode` | `true` | Oberfläche innerhalb von VS Code öffnen. |
| `mcbDigitalTwin.platformioPath` | leer | PlatformIO-Programmdatei; automatisch aus dem PlatformIO-Core bzw. PATH ermitteln. |
| `mcbDigitalTwin.autoInstallJtagDriver` | `true` | USB-JTAG-Zugriff automatisch einrichten: Windows-Treiber mit Administratorabfrage oder Linux-udev-Regel mit sudo im Terminal. |
| `mcbDigitalTwin.autoInstallGdb` | `true` | Veralteten Python-2.7-GDB unter Linux/macOS automatisch durch einen aktuellen Espressif-RISC-V-GDB für die Debugsitzung ersetzen. |

Die Erweiterung weist jedem VS-Code-Fenster automatisch einen freien Simulator-Port zu. Mehrere Fenster können dadurch unabhängige Simulationen öffnen. Öffnen, Laden, Neustart und Debuggen verwenden innerhalb des Fensters denselben Simulator. Die aktuelle Adresse steht unter **Ausgabe → MiniCtrlBox Digital Twin**.

Optional im Anwenderprojekt eine `mcb-digital-twin.json` anlegen, etwa für einen bevorzugten Port. Ist dieser bereits belegt, wird automatisch ein freier Port verwendet; eine fremde Simulation wird nicht übernommen. `0` bedeutet automatische Vergabe:

```json
{
  "port": 8765,
  "autoOpen": true
}
```

Für die normale Nutzung ist diese Datei nicht erforderlich.

## Wenn etwas nicht funktioniert

| Problem | Lösung |
| --- | --- |
| Python wird nicht gefunden | `mcbDigitalTwin.checkForUpdates` | `true` | Beim Start und danach täglich nach neuen Releases suchen. |
| `mcbDigitalTwin.pythonPath` auf den funktionierenden Python-Befehl oder Interpreterpfad setzen. |
| C++-Compiler fehlt | Visual Studio C++-Buildtools oder `g++`/`clang++` installieren. Details unter **Ausgabe → MiniCtrlBox Digital Twin** prüfen. |
| Kein Anwenderprojekt gefunden | Ordner mit `src/main.cpp` öffnen. Ein äußerer Ordner mit genau einem solchen Unterprojekt wird ebenfalls erkannt. |
| Ampeln bleiben dunkel | Programmstatus prüfen und das Kreuzungsmodul verbinden. Nur programmierte Ausgänge leuchten. |
| Oberfläche öffnet sich nicht | Die aktuelle Simulator-Adresse unter **Ausgabe → MiniCtrlBox Digital Twin** öffnen und dort auf Startfehler prüfen. |

## EEPROM und CAN im C++-Programm

<details>
<summary>Speicherpfade, unterstützte Aufrufe und CAN-Grenzen</summary>

Der Twin lädt seinen projektbezogenen EEPROM bereits beim Start. **EEPROM speichern** funktioniert auch ohne laufendes C++-Programm; nach dem vollständigen Beenden und erneuten Öffnen ist der gespeicherte Projektname sofort wieder sichtbar. Das mit `--project-root` ausgewählte Projekt bestimmt den Speicher.

`#include <EEPROM.h>` unterstützt `begin(size)` (1–4096 Bytes), `read`, `write`, `get`, `put`, `length`, `commit` und `end`. Erst `commit()` oder `end()` speichert Änderungen über Programm- und Twin-Neustarts hinweg. Der Speicher ist pro aufgelöstem Projektpfad getrennt und liegt unter `%LOCALAPPDATA%/MiniCtrlBoxDigitalTwin/eeprom` (Windows) bzw. `$XDG_DATA_HOME/MiniCtrlBoxDigitalTwin/eeprom` oder `~/.local/share/MiniCtrlBoxDigitalTwin/eeprom` (Linux/macOS). Temporäre C++-Builds können gelöscht werden, ohne den EEPROM zu verlieren.

Der Desktop-Teil von `CEeprom` in `MiniCtrlBox.h` bietet `begin()`, `isPresent`, `getAddress`, `getFreeSpace`, `readProjectName`, `writeProjectName`, `readUserData(buffer, length)` und `writeUserData(buffer, length)`. Für benutzerdefinierte Strukturen kannst du ihre Adresse und ihre Größe übergeben, zum Beispiel `readUserData(&daten, sizeof(daten))`. Der Projektname ist mit dem Eingabefeld der Oberfläche verbunden. Benutzerbytes teilen denselben Speicher wie `EEPROM`. CEeprom-Schreibaufrufe speichern sofort. Die Oberfläche zeigt die Bytes 0–15 in Hexadezimaldarstellung.

`#include <driver/twai.h>` unterstützt `twai_driver_install`, `twai_start`, `twai_stop`, `twai_driver_uninstall`, `twai_transmit` und `twai_receive` mit `twai_message_t`, Standard-/Extended-Identifiern und bis zu acht Datenbytes. Die unterstützte Konfiguration ist `TWAI_TIMING_CONFIG_500KBITS()` mit `TWAI_FILTER_CONFIG_ACCEPT_ALL()` und `TWAI_MODE_NORMAL` oder `TWAI_MODE_NO_ACK`. Andere Filter/Bitraten werden ausdrücklich abgewiesen. `CCanBus` bietet außerdem `Frame` (`canIdentifier`, `dlc`, `data[8]`), `start`, `stop`, `restart`, `transmit` und `receive` als einfache Desktop-Schnittstelle.

Bei laufendem C++-Programm sendet das CAN-Feld an dessen Eingang; **CAN empfangen** zeigt ausschließlich dessen gesendete Antwort. Die CAN-ID kann beispielsweise als `0x101` eingegeben werden. Ohne Anwenderprogramm bleibt der bisherige Python-CAN-Test verfügbar. Das ursprüngliche Ampelprogramm bleibt unverändert und verwendet EEPROM/CAN deshalb erst, wenn es selbst entsprechende Aufrufe enthält.

Dies ist eine Verhaltenssimulation: keine elektrischen Signale, Arbitration, Bus-Off-Simulation oder registergenaue ESP32-Emulation. Senden und Empfangen sind nicht blockierend; Timeout-Parameter werden nur zur Quellcodekompatibilität angenommen. Während `delay()` oder eines Debug-Halts eintreffende CAN-Frames werden bis zum nächsten `loop()`-Durchlauf gepuffert. Ein- und Ausgangspuffer halten jeweils bis zu 256 Frames. Weitere MiniCtrlBoxLib-/ESP-IDF-Aufrufe werden nicht automatisch unterstützt.

</details>

## Entwicklung

**Werkzeuge → Unit-Tests ausführen** führt die Tests von Erweiterung und Simulator lokal auf deinem PC aus. Ergebnisse und übersprungene Tests stehen in der Ausgabe. Der GitHub-Workflow ist deaktiviert; dafür entstehen keine GitHub-Actions-Rechenkosten. [Umfang und Voraussetzungen](docs/TESTS.md).

| Ordner | Inhalt |
| --- | --- |
| `mcb_digital_twin/` | Zentraler Python-Simulator und Tests. |
| `vscode-extension/` | Erweiterung einschließlich mitgeliefertem Simulator. |
| `docs/images/` | Vorschaubilder und Installationsgrafik. |

Simulator ohne Erweiterung starten:

```bash
python mcb_digital_twin/web_app.py
```

Danach `http://127.0.0.1:8765` öffnen.

Prüfen und das Paket bauen:

```bash
node --check vscode-extension/extension.js
node vscode-extension/test/upload.test.js
python -m unittest discover -s mcb_digital_twin -p "test_*.py"
python vscode-extension/build_vsix.py
```

Ergebnis: `vscode-extension/mcb-digital-twin-<Version>.vsix`; die Versionsnummer stammt aus `vscode-extension/package.json`. Dieses Paket über **Aus VSIX installieren…** installieren und das VS-Code-Fenster neu laden. Versionshistorie: [CHANGELOG.md](CHANGELOG.md).

## Projekt und Mitwirkende

Dieses Projekt simuliert die reale **MiniCtrlBox**, die Herr **[Christoph Kilgenstein](https://github.com/chriskilgi)** entwickelt hat. Du erreichst ihn unter [Christoph.Kilgenstein@lehrer.technikerschule-erlangen.de](mailto:Christoph.Kilgenstein@lehrer.technikerschule-erlangen.de).

> **Mit KI-Unterstützung entwickelt:** Dieses Projekt wurde mit Hilfe von künstlicher Intelligenz (OpenAI Codex) entwickelt und dokumentiert.
