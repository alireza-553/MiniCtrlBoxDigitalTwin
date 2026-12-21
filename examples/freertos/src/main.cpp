#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/queue.h>

// Lehrbeispiel: Die lange Wartezeit im Mutex macht die Vererbung sichtbar.
// In einer Anwendung den geschützten Abschnitt möglichst kurz halten.
SemaphoreHandle_t zugriff;
QueueHandle_t messwerte;
int letzterWert = 0;

void sensor(void*) {
    for (int wert = 1; ; ++wert) {
        xSemaphoreTake(zugriff, portMAX_DELAY);
        letzterWert = wert;
        xQueueSend(messwerte, &wert, portMAX_DELAY);
        vTaskDelay(pdMS_TO_TICKS(1200));
        xSemaphoreGive(zugriff);
        vTaskDelay(pdMS_TO_TICKS(800));
    }
}

void auswertung(void*) {
    int eingang;
    for (;;) {
        xQueueReceive(messwerte, &eingang, portMAX_DELAY);
        xSemaphoreTake(zugriff, portMAX_DELAY);
        const int kopie = letzterWert;
        xSemaphoreGive(zugriff);
        if (kopie == eingang) digitalWrite(0, kopie % 2);
    }
}

void setup() {
    pinMode(0, OUTPUT);
    zugriff = xSemaphoreCreateMutex();
    messwerte = xQueueCreate(1, sizeof(int));
    xTaskCreate(auswertung, "Auswertung", 2048, nullptr, 4, nullptr);
    xTaskCreate(sensor, "Sensor", 2048, nullptr, 2, nullptr);
}

void loop() {
    delay(25);
}
