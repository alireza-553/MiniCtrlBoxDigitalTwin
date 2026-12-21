#include <Arduino.h>
#include <freertos/event_groups.h>
#include <freertos/timers.h>

EventGroupHandle_t signale;
TaskHandle_t eingabe;
constexpr unsigned TASTE = 1, TAKT = 2;

void IRAM_ATTR tastendruck() {
    BaseType_t geweckt = pdFALSE;
    vTaskNotifyGiveFromISR(eingabe, &geweckt);
    if (geweckt) portYIELD_FROM_ISR();
}

void taste(void*) {
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        xEventGroupSetBits(signale, TASTE);
    }
}

void takt(TimerHandle_t) {
    xEventGroupSetBits(signale, TAKT);
}

void ausgabe(void*) {
    bool an = false;
    for (;;) {
        // Erst wenn beide Ereignisse vorliegen, wechselt der Ausgang.
        xEventGroupWaitBits(signale, TASTE | TAKT, pdTRUE, pdTRUE, portMAX_DELAY);
        an = !an;
        digitalWrite(1, an);
    }
}

void setup() {
    pinMode(0, INPUT_PULLUP);
    pinMode(1, OUTPUT);
    signale = xEventGroupCreate();
    xTaskCreate(taste, "Taster", 4096, nullptr, 3, &eingabe);
    xTaskCreate(ausgabe, "Ausgabe", 4096, nullptr, 2, nullptr);
    attachInterrupt(digitalPinToInterrupt(0), tastendruck, FALLING);
    auto timer = xTimerCreate("Takt", pdMS_TO_TICKS(1500), pdTRUE, nullptr, takt);
    xTimerStart(timer, 0);
}

void loop() {
    delay(10);
}
