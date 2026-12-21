# Kurze Blinkphasen im Digital Twin

Ab Erweiterung 0.3.14 empfängt die Oberfläche Zustandsänderungen über eine dauerhafte Verbindung (`/api/events`, [Server-Sent Events](begriffe/README.md#sse)). Der Server prüft den aktuellen Zustand alle 5 ms und sendet Änderungen sofort weiter. Die bisherigen Abfragen alle 250 ms konnten kurze Ein-/Aus-Phasen verpassen und langsames oder unregelmäßiges Blinken vortäuschen.

Auch die zusätzliche Pause von 20 ms nach jedem `loop()`-Durchlauf entfällt bei zeitgesteuerten Schleifen. `delay(20)` bleibt eine Wartezeit von 20 ms im C++-Programm. Während `delay()` in der Hauptschleife sowie nach `setup()` und `loop()` werden Zustände übertragen. Die Oberfläche übernimmt Task-Ausgaben beim nächsten solchen Zustandsbericht.

## Thread-Prioritäten

Für Mutex, Semaphore, Nachrichten und Wartezustände gibt es eine [FreeRTOS-Anleitung mit C++-Beispiel](FREERTOS.md).

Sobald Task-Ausführungszeiten vorliegen, erscheint in der Weboberfläche **Thread-Prioritäten**. Mit **Zeitfenster** wechselst du zwischen 2 s, 500 ms und 100 ms. **Ansicht anhalten** friert das Diagramm zum Lesen ein. Das C++-Programm läuft währenddessen weiter. Auch die angehaltene Ansicht lässt sich zoomen.

Die Taskspuren bleiben während des Programmlaufs sichtbar. Gelbe Kanten markieren Unterbrechungen durch höher priorisierte Tasks. Bei der Fortsetzung beginnt auf derselben Spur eine neue Fläche. Die Zeile **Leerlauf** markiert aufgezeichnete Zeiten, in denen kein Task aktiv war. Schraffierte Flächen zeigen Bereiche außerhalb der Aufzeichnung.

Der Desktop-Simulator berücksichtigt die Priorität aus `xTaskCreate(..., prioritaet, ...)`. Unter den bereiten Tasks läuft zuerst der mit dem höheren Zahlenwert. Bei gleicher Priorität kann `taskYIELD()` oder `vTaskDelay(0)` an einen wartenden Task übergeben. Mit `vTaskDelay(20)` wartet der Task mindestens 20 ms und gibt anderen bereiten Tasks währenddessen Zeit.

`setup()` und `loop()` laufen im simulierten Arduino-Haupttask mit Priorität 1. Wenn der Twin auf die nächsten Eingaben wartet, gibt der Haupttask den Scheduler frei. Beim Aufruf von `millis()`, `digitalRead()` oder `digitalWrite()` kann ein bereiter Task mit höherer Priorität den laufenden Task unterbrechen. Eine rechenintensive Endlosschleife ohne solche Stellen kann andere Tasks blockieren. Die Zeiten stammen aus dem Desktop-Simulator. Für das genaue ESP32-Zeitverhalten ist ein Test am Gerät nötig.

20 ms ein und 20 ms aus ergeben eine volle Periode von 40 ms, also ungefähr 25 Blinkzyklen pro Sekunde. Das kann bereits wie Flimmern wirken. Bildschirmfrequenz, Betriebssystem, Browser und Rechnerlast begrenzen die Darstellung; der Digital Twin ist keine Echtzeitsimulation und kein Messgerät für exakte Signalzeiten. Unterbrechungen und blockierte Hauptschleifen können weiterhin Änderungen verdecken. Der Simulator verlangsamt den Blinkcode nicht absichtlich, um die Phasen besser sichtbar zu machen.

Wird die Verbindung unterbrochen, verbindet der Browser sich automatisch neu und bekommt den aktuellen Zustand. Es werden keine vergangenen Blinkphasen nachträglich langsam abgespielt. Der Endpunkt `/api/state` bleibt für die Erweiterung und andere Abfragen erhalten.
