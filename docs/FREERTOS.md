# FreeRTOS im Digital Twin ab 0.5.0

## Prioritätsvererbung beobachten

1. Öffne [examples/freertos](../examples/freertos) als Projekt in VS Code. Wähle **Digital Twin → Projekt laden und starten**.
2. Klappe **Thread-Prioritäten** auf. Unter der Zeitachse siehst du den Zustand jedes Tasks zum Zeitpunkt der letzten Aufnahme. Mit **Ansicht anhalten** frierst du Diagramm und Zustände gemeinsam ein. Das Programm läuft weiter.
3. **Auswertung** hat Priorität 4 und wartet zunächst auf eine Nachricht. **Sensor** mit Priorität 2 sperrt einen Mutex und sendet einen Messwert über die Queue.
4. Die Nachricht weckt **Auswertung**. Sie braucht denselben Mutex und muss auf **Sensor** warten. Diese Abhängigkeit von einem Task niedrigerer Priorität nennt man Prioritätsinversion. Die Karte nennt den Mutex und zeigt mit einem Pfeil auf den Besitzer.
5. **Sensor** erhält vorübergehend Priorität 4. Damit kann ein weiterer bereiter Task mit Priorität 3 ihn nicht verdrängen. Die Vererbung verkürzt keine Wartezeit. Im Beispiel wartet der Sensor absichtlich 1,2 Sekunden im geschützten Abschnitt, damit der Wechsel sichtbar bleibt.
6. Nach der Freigabe fällt **Sensor** wieder auf 2 zurück. **Auswertung** liest den gemeinsamen Wert und wartet auf die nächste Nachricht. Der Durchlauf wiederholt sich etwa alle zwei Sekunden.

**Experiment** Ändere im [Quelltext](../examples/freertos/src/main.cpp) die Priorität der Auswertung von 4 auf 1 und lade das Projekt neu. Der Sensor behält jetzt seine höhere Priorität. Im normalen Programm sollten geschützte Abschnitte so kurz wie möglich bleiben.

## Zustände lesen

| Zustand | Bedeutung |
| --- | --- |
| Bereit | Der Task könnte laufen und wartet auf die CPU. |
| Aktiv | Der Task hat gerade die CPU. Kurze Abschnitte sieht man oft nur im Zeitraster. |
| Blockiert | Der Task wartet auf Zeitablauf, einen Mutex, ein Signal, eine Nachricht oder Platz in einer Queue. |
| Pausiert | Der Task wurde mit `vTaskSuspend` angehalten. |
| Beendet | Die Taskfunktion ist zurückgekehrt oder der Task wurde gelöscht. |

Ein **Deadlock** wird gemeldet, wenn ein Task unbegrenzt auf einen eigenen nicht rekursiven Mutex wartet oder sich ein geschlossener Kreis von Mutex-Besitzern gegenseitig unbegrenzt blockiert. Ein endliches Timeout kann den Kreis auflösen. Warteketten über Queues, Semaphore oder verlorene Signale erkennt diese Prüfung nicht. Die Warnung gibt keine Sperren frei. Korrigiere die Sperrreihenfolge und starte das Projekt neu.

## Unterstützte Aufrufe

| Zweck | Funktionen |
| --- | --- |
| Tasks | `xTaskCreate`, `xTaskGetCurrentTaskHandle`, `vTaskDelay`, `taskYIELD`, `vTaskSuspend`, `vTaskResume`, `vTaskDelete` |
| Priorität | `vTaskPrioritySet`, `uxTaskPriorityGet`. Bei einem Mutex unterscheidet der Twin zwischen Basispriorität und geerbter Priorität. |
| Synchronisation | `xSemaphoreCreateMutex`, `xSemaphoreCreateBinary`, `xSemaphoreCreateCounting`, `xSemaphoreTake`, `xSemaphoreGive`, `uxSemaphoreGetCount`, `vSemaphoreDelete` |
| FIFO-Queue | `xQueueCreate`, `xQueueSend`, `xQueueSendToBack`, `xQueueReceive`, `uxQueueMessagesWaiting`, `vQueueDelete` |

Ein Tick entspricht im Twin einer Millisekunde. Bei Take, Send und Receive bedeutet 0 sofortige Rückkehr und `portMAX_DELAY` unbegrenztes Warten. Prüfe den Rückgabewert. Queues kopieren die beim Erzeugen festgelegte Anzahl von Bytes. Gib einen Mutex vor dem Löschen des Besitzers frei. Nur der Besitzer darf ihn freigeben. Binäre und zählende Semaphore haben keinen Besitzer und vererben keine Priorität.

## Signale und Timer ab 0.6.0

Öffne [freertos-signale](../examples/freertos-signale/src/main.cpp) als Projektordner. Starte den Twin, verbinde das Kreuzungsmodul und öffne **Thread-Prioritäten**.

1. Nach 1,5 Sekunden setzt der Software-Timer das Bit `0x2`. Bei **Ausgabe** steht jetzt `0x2 / 0x3`. Für die Freigabe fehlt das Bit `0x1`.
2. Drücke die linke Taste der MiniCtrlBox. Die fallende Flanke benachrichtigt den Task **Taster**. Er setzt das fehlende Bit.
3. **Ausgabe** schaltet GPIO 1 um und löscht beide Bits beim Verlassen der Wartefunktion. Drückst du die Taste vor dem Timer, wartet der Task auf den nächsten Takt. Mehrere Tastendrücke setzen dasselbe Bit.

| Mechanismus | Umsetzung im Twin |
| --- | --- |
| Event Groups | `xEventGroupCreate`, `SetBits`, `ClearBits`, `GetBits`, `WaitBits` und `vEventGroupDelete`. Ein Task kann auf einzelne oder alle Bits warten. Alle passenden Tasks sehen die Bits vor dem automatischen Löschen. |
| Task Notifications | `xTaskNotify`, `xTaskNotifyWait`, `xTaskNotifyGive`, `ulTaskNotifyTake` und `vTaskNotifyGiveFromISR`. Pro Task gibt es einen Benachrichtigungswert. |
| Software-Timer | `xTimerCreate`, `xTimerStart`, `xTimerStop`, `xTimerReset`, `xTimerChangePeriod`, `xTimerIsTimerActive`, `pvTimerGetTimerID` und `xTimerDelete`. Einmalige und wiederholte Aufrufe laufen in einem gemeinsamen Timerdienst. Halte die Rückruffunktionen kurz. |
| GPIO und Alarm | `attachInterrupt` und `detachInterrupt` für die Taster an GPIO 0 und 3 mit `RISING`, `FALLING` oder `CHANGE`. Die Eingaben werden beim Austausch mit der Hauptschleife eingelesen. Langes Blockieren in `loop()` verzögert Eingaben. `timerBegin`, `timerAttachInterrupt` und `timerAlarmWrite` mit `timerAlarmEnable` oder `timerAlarm` modellieren Alarme über den Timerdienst. |

## Zeitscheiben und Starvation

Bei gleicher Priorität wechselt der Twin nach einer Millisekunde am nächsten [Wechselpunkt](BLINKEN.md#thread-prioritäten) zu einem bereitstehenden Task. Die Warnung **Starvation?** erscheint, sobald ein ausführbarer Task mindestens eine Sekunde ohne CPU-Zuteilung wartet. Das ist ein Hinweis. Ein Task im Delay oder beim Warten auf ein Signal zählt nicht als bereit.

## Speicherwerte richtig lesen

Das Heap-Modell hat ein festes Budget von 320 KiB. Es zählt reservierte Task-Stacks, Queue-Nutzdaten und Speicher aus `pvPortMalloc`. Mit `vPortFree` gibst du diesen Speicher frei und mit `xPortGetFreeHeapSize` fragst du den Rest ab. Normale C++-Allokationen und Verwaltungsdaten sind nicht enthalten.

Die Stack-Anzeige vergleicht die größte an Wechselpunkten beobachtete Differenz der Desktop-Stackadressen mit der konfigurierten Stackgröße. `uxTaskGetStackHighWaterMark` gibt den geschätzten Rest in Bytes zurück. Kurze Spitzen zwischen Messpunkten können fehlen. Der Wert eignet sich nicht zur Dimensionierung eines ESP32-Stacks.

Der Desktop-Adapter modelliert einen Kern. Verschachtelte Mutex-Vererbung, Alarmgenauigkeit und Interrupt-Kontext können vom ESP32 abweichen. Beliebige C++-Anweisungen werden nicht erzwungen unterbrochen. Für verbindliche Zeit- und Speichermessungen nutze die Hardware.
