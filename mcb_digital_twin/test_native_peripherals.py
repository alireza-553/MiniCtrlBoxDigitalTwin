"""Exercise the actual C++ desktop process through the web controller."""

from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from mcb_digital_twin.native_runner import _compiler
from mcb_digital_twin.web_app import SimulationController


class NativePeripheralTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            _compiler()
        except (ValueError, OSError) as error:
            raise unittest.SkipTest(str(error)) from error

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="mcb-peripheral-test-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / "src").mkdir()
        self.temp_patch = patch("mcb_digital_twin.native_runner.tempfile.gettempdir", return_value=self.directory.name)
        self.temp_patch.start()
        self.addCleanup(self.temp_patch.stop)
        self.storage_patch = patch("mcb_digital_twin.native_runner._storage_directory", return_value=self.root / "eeprom")
        self.storage_patch.start()
        self.addCleanup(self.storage_patch.stop)
        self.controller = SimulationController()
        self.addCleanup(self.controller.program.stop)

    def start(self, source):
        (self.root / "src/main.cpp").write_text(source, encoding="utf-8")
        self.controller.action({"action": "program_start", "path": self.directory.name})

    def wait_for(self, predicate):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            state = self.controller.state()
            self.assertEqual(state["program_error"], "")
            if predicate(state):
                return state
            time.sleep(.02)
        self.fail("Native peripheral state did not arrive")

    def test_eeprom_commit_restart_and_ui_share_storage(self):
        self.start('''
#include <MiniCtrlBox.h>
#include <EEPROM.h>
using namespace nspMiniCtrlBox;
CEeprom storage;
COLed oled;
void setup(){
 EEPROM.begin(16);
 auto count=EEPROM.read(0);EEPROM.write(0,count+1);EEPROM.commit();
 if(count==0)storage.writeProjectName("Ampel");
 oled.printfLine(0,"%u",unsigned(count+1));
}
void loop(){oled.printLine(1,storage.readProjectName().c_str());}
''')
        self.assertEqual(self.controller.state()["eeprom_bytes"][0], 1)
        self.assertEqual(self.controller.state()["project"], "Ampel")
        self.controller.action({"action": "eeprom", "text": "Test ä"})
        # Existing OLED transport escapes UTF-8 byte by byte.
        self.wait_for(lambda state: state["oled"][1].startswith("Test "))
        self.controller.program.stop()
        self.controller = SimulationController()
        self.addCleanup(self.controller.program.stop)
        self.controller.action({"action": "program_start", "path": self.directory.name})
        self.assertEqual(self.controller.state()["eeprom_bytes"][0], 2)
        self.assertEqual(self.controller.state()["project"], "Test ä")

        old_pid = self.controller.program.process.pid
        self.controller.action({"action": "twin_restart"})
        self.addCleanup(self.controller.program.stop)
        self.assertNotEqual(self.controller.program.process.pid, old_pid)
        self.assertEqual(self.controller.state()["eeprom_bytes"][0], 3)
        self.assertEqual(self.controller.state()["project"], "Test ä")

    def test_both_main_buttons_switch_cpp_mode_once_per_joint_press(self):
        self.start('''
#include <MiniCtrlBox.h>
using namespace nspMiniCtrlBox;
CButton left(PIN_BUTTON_LEFT), right(PIN_BUTTON_RIGHT); COLed display;
bool l=false,r=false,held=false;unsigned mode=0;
void setup(){display.begin();display.printfLine(0,"Mode %u",mode);}
void loop(){
 if(left.hasButtonPressed())l=true;if(right.hasButtonPressed())r=true;
 if(l&&r&&!held){held=true;display.printfLine(0,"Mode %u",++mode);}
 if(left.hasButtonReleased())l=false;if(right.hasButtonReleased())r=false;
 if(!l&&!r)held=false;
 delay(10);
}
''')
        for expected in (1, 2):
            self.controller.action({"action": "main_buttons", "states": {"left": True, "right": True}})
            self.wait_for(lambda state: state["oled"][0] == f"Mode {expected}")
            time.sleep(.1)
            self.assertEqual(self.controller.state()["oled"][0], f"Mode {expected}")
            self.controller.action({"action": "main_buttons", "states": {"left": False, "right": False}})
            time.sleep(.05)

    def test_twai_receives_web_frame_and_returns_real_program_response(self):
        self.start('''
#include <MiniCtrlBox.h>
#include <driver/twai.h>
void setup(){
 auto general=TWAI_GENERAL_CONFIG_DEFAULT(GPIO_NUM_20,GPIO_NUM_21,TWAI_MODE_NORMAL);
 auto timing=TWAI_TIMING_CONFIG_500KBITS();auto filter=TWAI_FILTER_CONFIG_ACCEPT_ALL();
 twai_driver_install(&general,&timing,&filter);twai_start();
}
void loop(){twai_message_t message{};if(twai_receive(&message,0)==ESP_OK){
 if(message.identifier==0x101){message.identifier=0x100;message.data[0]='!';twai_transmit(&message,0);}
}}
''')
        self.controller.action({"action": "can", "identifier": "0x101", "text": "HALLO"})
        self.wait_for(lambda state: state["can"] == "!ALLO")
        with self.assertRaises(ValueError):
            self.controller.action({"action": "can", "identifier": "0x20000000", "text": "bad"})
        with self.assertRaises(ValueError):
            self.controller.action({"action": "can", "text": "123456789"})

    def test_ccanbus_and_eeprom_bounds(self):
        self.start('''
#include <MiniCtrlBox.h>
#include <EEPROM.h>
using namespace nspMiniCtrlBox;
CCanBus bus; COLed oled;
void setup(){
 bool invalid=EEPROM.begin(5000);EEPROM.begin(16);EEPROM.write(16,99);
 uint32_t value=0x12345678,actual=0;EEPROM.put(4,value);EEPROM.get(4,actual);
 oled.printfLine(0,"%d %d %d",invalid,EEPROM.read(16),value==actual);bus.start();
}
void loop(){CCanBus::Frame frame;if(bus.receive(frame,0))bus.transmit(frame,0);}
''')
        self.assertEqual(self.controller.state()["oled"][0], "0 0 1")
        self.controller.action({"action": "can", "text": "Echo"})
        self.wait_for(lambda state: state["can"] == "Echo")
        self.controller.action({"action": "can", "identifier": "0x1fffffff", "text": "12345678"})
        self.wait_for(lambda state: state["can"] == "12345678")
        self.assertEqual(self.controller.program.eeprom_memory[4], 0)

    def test_ceeprom_begin_and_struct_data_survive_restart(self):
        self.start('''
#include <MiniCtrlBox.h>
using namespace nspMiniCtrlBox;
struct Settings { int onTime; int offTime; };
CEeprom eeprom;
COLed oled;
void setup(){
 const bool ready=eeprom.begin();
 Settings data{};
 const bool read=eeprom.readUserData(&data,sizeof(data));
 const bool bounds=eeprom.readUserData(&data,eeprom.getFreeSpace()+1);
 oled.printfLine(0,"%d %d %d %d %d",ready,read,bounds,data.onTime,data.offTime);
 const Settings updated{20,500};
 eeprom.writeUserData(&updated,sizeof(updated));
}
void loop(){}
''')
        self.assertEqual(self.controller.state()["oled"][0], "1 1 0 0 0")
        self.controller.action({"action": "program_start", "path": self.directory.name})
        self.assertEqual(self.controller.state()["oled"][0], "1 1 0 20 500")

    def test_event_groups_and_notifications(self):
        self.start('''
#include <freertos/event_groups.h>
EventGroupHandle_t g;
TaskHandle_t a,b;
void worker(void* arg){
 int pin=arg?1:0;
 auto bits=xEventGroupWaitBits(g,3,pdTRUE,pdTRUE,portMAX_DELAY);
 digitalWrite(pin,bits==3);
 uint32_t v=0;
 if(arg)digitalWrite(2,xTaskNotifyWait(0,~0u,&v,portMAX_DELAY) && v==17);
 else digitalWrite(3,ulTaskNotifyTake(pdTRUE,portMAX_DELAY)==1);
}
void setup(){
 g=xEventGroupCreate();
 xTaskCreate(worker,"A",4096,nullptr,3,&a);
 xTaskCreate(worker,"B",4096,&g,4,&b);
 xEventGroupSetBits(g,1);
 delay(300);
 xEventGroupSetBits(g,2);
 digitalWrite(4,xEventGroupGetBits(g)==0);
 xTaskNotifyGive(a);
 xTaskNotify(b,17,eSetBits);
 digitalWrite(5,!xEventGroupWaitBits(g,4,0,0,15) && !ulTaskNotifyTake(0,15));
 vEventGroupDelete(g);
}
void loop(){}
''')
        state = self.wait_for(lambda s: sum(t.get("mask") == 3 for t in s["task_states"]) == 2)
        self.assertEqual(state["task_states"][1]["count"], 1)
        self.assertGreater(state["task_states"][1]["peak"], 0)
        self.wait_for(lambda s: self.controller.program.snapshot["pins"][5])
        self.assertEqual(self.controller.program.snapshot["pins"][:6], [1]*6)

    def test_gpio_and_timer_callbacks(self):
        self.start('''
#include <freertos/timers.h>
int calls=0;
void tick(TimerHandle_t t){
 if(++calls==3){xTimerStop(t,0);digitalWrite(1,1);}
}
void IRAM_ATTR alarm(){digitalWrite(2,1);}
void IRAM_ATTR press(){digitalWrite(4,digitalRead(0)==LOW);}
void setup(){
 pinMode(0,INPUT_PULLUP);
 attachInterrupt(digitalPinToInterrupt(0),press,FALLING);
 auto hw=timerBegin(0,80,true);
 timerAttachInterrupt(hw,alarm,true);
 timerAlarmWrite(hw,50000,false);
 timerAlarmEnable(hw);
 auto t=xTimerCreate("tick",25,pdTRUE,nullptr,tick);
 xTimerStart(t,0);
 delay(230);
 digitalWrite(5,calls==3 && !xTimerIsTimerActive(t));
 timerEnd(hw);
 xTimerDelete(t,0);
}
void loop(){}
''')
        self.wait_for(lambda s: self.controller.program.snapshot["pins"][5])
        self.controller.action({"action": "main_buttons", "states": {"left": True, "right": False}})
        self.wait_for(lambda s: self.controller.program.snapshot["pins"][4])
        self.assertEqual(self.controller.program.snapshot["pins"][1:3], [1, 1])

    def test_slices_and_heap(self):
        self.start('''
#include <Arduino.h>
bool seen=false;
void peer(void*){seen=true;}
void low(void*){digitalWrite(1,1);}
void setup(){
 auto free=xPortGetFreeHeapSize();
 void* p=pvPortMalloc(123);
 digitalWrite(2,p && xPortGetFreeHeapSize()==free-123 && !pvPortMalloc(free));
 vPortFree(p);
 digitalWrite(3,xPortGetFreeHeapSize()==free);
 xTaskCreate(peer,"peer",4096,nullptr,1,nullptr);
 auto start=millis();
 while(!seen && millis()-start<100){}
 digitalWrite(4,seen);
 xTaskCreate(low,"low",3072,nullptr,0,nullptr);
}
void loop(){}
''')
        state = self.wait_for(lambda s: len(s["task_states"]) == 3)
        self.assertEqual(self.controller.program.snapshot["pins"][2:5], [1]*3)
        self.assertEqual(state["task_states"][2]["stack"], 3072)
        self.assertGreater(state["heap_total"], state["heap_free"])

    def test_starvation_warning_and_recovery(self):
        self.start('''
#include <Arduino.h>
void low(void*){digitalWrite(1,1);}
void busy(void*){auto start=millis();while(millis()-start<1800){}}
void setup(){
 xTaskCreate(low,"low",2048,nullptr,0,nullptr);
 xTaskCreate(busy,"busy",4096,nullptr,3,nullptr);
}
void loop(){}
''')
        state = self.wait_for(lambda s: any(t.get("starved_ms") for t in s["task_states"]))
        self.assertEqual(state["task_states"][1]["status"], "ready")
        self.wait_for(lambda s: s["task_states"][1]["status"] == "ended")

    def test_mutex_inheritance_and_priority_restore(self):
        self.start('''
#include "freertos/semphr.h"
#include "freertos/task.h"
SemaphoreHandle_t lock;
void high(void*){
 if(xSemaphoreTake(lock,portMAX_DELAY)){
  digitalWrite(2,HIGH);
  xSemaphoreGive(lock);
 }
 vTaskDelete(nullptr);
 digitalWrite(3,HIGH);
}
void low(void*){
 xSemaphoreTake(lock,0);
 xTaskCreate(high,"Empfänger",2048,nullptr,5,nullptr);
 digitalWrite(0,uxTaskPriorityGet(nullptr)==5);
 vTaskDelay(450);
 xSemaphoreGive(lock);
 digitalWrite(1,uxTaskPriorityGet(nullptr)==2);
}
void setup(){
 lock=xSemaphoreCreateMutex();
 xTaskCreate(low,"low",2048,nullptr,2,nullptr);
}
void loop(){}
''')
        state = self.wait_for(lambda s: any(t.get("owner") for t in s["task_states"]))
        _, low, high = state["task_states"]
        self.assertEqual((low["base"], low["priority"]), (2, 5))
        self.assertEqual((high["owner"], high["name"]), (low["id"], "Empfänger"))
        self.assertFalse(high.get("deadlock"))
        state = self.wait_for(lambda s: s["task_states"][1]["status"] == "ended")
        self.assertEqual(self.controller.program.snapshot["pins"][:4], [1, 1, 1, 0])
        self.assertEqual(state["task_states"][1]["priority"], 2)

    def test_queues_semaphores_and_task_controls(self):
        self.start('''
#include "freertos/queue.h"
#include "freertos/semphr.h"
QueueHandle_t queue;
SemaphoreHandle_t ready;
TaskHandle_t handle;
void worker(void*){
 int n=0;
 xQueueReceive(queue,&n,portMAX_DELAY);
 digitalWrite(0,n==42);
 vTaskSuspend(nullptr);
 digitalWrite(1,uxTaskPriorityGet(nullptr)==4);
 xSemaphoreGive(ready);
 vTaskDelay(1000);
 digitalWrite(6,1);
}
void setup(){
 ready=xSemaphoreCreateBinary();
 queue=xQueueCreate(1,sizeof(int));
 xTaskCreate(worker,"worker",1024,nullptr,2,&handle);
 int n=42;
 xQueueSend(queue,&n,0);
 vTaskPrioritySet(handle,4);
 vTaskResume(handle);
 digitalWrite(2,xSemaphoreTake(ready,0) && !xSemaphoreTake(ready,15));
 vTaskDelete(handle);
 auto count=xSemaphoreCreateCounting(2,1);
 digitalWrite(3,xSemaphoreGive(count) && !xSemaphoreGive(count) && uxSemaphoreGetCount(count)==2);
 digitalWrite(4,xQueueSend(queue,&n,0) && !xQueueSend(queue,&n,10));
 digitalWrite(5,xQueueReceive(queue,&n,0) && n==42 && !xQueueReceive(queue,&n,10));
 vSemaphoreDelete(count);
 vSemaphoreDelete(ready);
 vQueueDelete(queue);
}
void loop(){}
''')
        self.wait_for(lambda s: len(s["task_states"]) == 2 and not self.controller.program.waiting)
        self.assertEqual(self.controller.program.snapshot["pins"][:7], [1]*6+[0])

    def test_deadlock_including_loop_task_stays_observable(self):
        self.start('''
#include <Arduino.h>
SemaphoreHandle_t a,b;
void second(void*){
 xSemaphoreTake(b,0);
 xSemaphoreTake(a,portMAX_DELAY);
}
void setup(){
 a=xSemaphoreCreateMutex(); b=xSemaphoreCreateMutex();
 xSemaphoreTake(a,0);
 xTaskCreate(second,"second",1024,nullptr,3,nullptr);
 xSemaphoreTake(b,portMAX_DELAY);
}
void loop(){}
''')
        state = self.wait_for(lambda s: sum(bool(t.get("deadlock")) for t in s["task_states"]) == 2)
        self.assertEqual([t["owner"] for t in state["task_states"]], [1, 0])
        time.sleep(2.2)
        self.assertTrue(self.controller.program.running)
        self.assertGreater(self.controller.state()["task_clock_us"], state["task_clock_us"])

    def test_finite_wait_does_not_report_deadlock(self):
        self.start('''
#include <Arduino.h>
void worker(void*){
 auto lock=xSemaphoreCreateMutex();
 xSemaphoreTake(lock,0);
 digitalWrite(0,!xSemaphoreTake(lock,350));
 xSemaphoreGive(lock);
}
void setup(){xTaskCreate(worker,"worker",2048,nullptr,2,nullptr);}
void loop(){}
''')
        state = self.wait_for(lambda s: any(t.get("resource") for t in s["task_states"]))
        self.assertFalse(any(t.get("deadlock") for t in state["task_states"]))
        self.wait_for(lambda s: s["task_states"][1]["status"] == "ended")
        self.assertEqual(self.controller.program.snapshot["pins"][0], 1)

    def test_full_queue_sender_and_paused_receiver(self):
        self.start('''
#include <Arduino.h>
QueueHandle_t q;
TaskHandle_t receiver;
void readValues(void*){
 vTaskSuspend(nullptr);
 int a=0,b=0;
 xQueueReceive(q,&a,portMAX_DELAY);
 xQueueReceive(q,&b,portMAX_DELAY);
 digitalWrite(0,a==10 && b==20);
}
void writeValues(void*){
 int n=10;
 xQueueSend(q,&n,0);
 n=20;
 xQueueSend(q,&n,portMAX_DELAY);
}
void setup(){
 q=xQueueCreate(1,sizeof(int));
 xTaskCreate(readValues,"reader",1024,nullptr,2,&receiver);
 xTaskCreate(writeValues,"writer",1024,nullptr,3,nullptr);
 vTaskDelay(450);
 vTaskResume(receiver);
}
void loop(){}
''')
        state = self.wait_for(lambda s: any(t.get("sending") for t in s["task_states"]))
        _, reader, writer = state["task_states"]
        self.assertEqual(reader["status"], "paused")
        self.assertEqual((writer["resource"], writer["count"]), ("Queue #1", 1))
        self.wait_for(lambda s: s["task_states"][1]["status"] == "ended")
        self.assertEqual(self.controller.program.snapshot["pins"][0], 1)

    def test_loop_task_alone_can_deadlock(self):
        self.start('''
#include <Arduino.h>
void setup(){
 auto lock=xSemaphoreCreateMutex();
 xSemaphoreTake(lock,0);
 digitalWrite(0,1);
 xSemaphoreTake(lock,portMAX_DELAY);
}
void loop(){}
''')
        state = self.wait_for(lambda s: any(t.get("deadlock") for t in s["task_states"]))
        self.assertEqual(state["task_states"][0]["owner"], 0)
        self.assertEqual(self.controller.program.snapshot["pins"][0], 1)

    def test_freertos_priority_and_equal_priority_yield(self):
        self.start('''
#include <MiniCtrlBox.h>
using namespace nspMiniCtrlBox;
COLed oled;
std::string order;
void high(void*) { order += 'H'; }
void first(void*) { order += 'A'; taskYIELD(); order += 'C'; }
void second(void*) { order += 'B'; }
void setup() {
 xTaskCreate(first,"first",1024,nullptr,0,nullptr);
 xTaskCreate(second,"second",1024,nullptr,0,nullptr);
 xTaskCreate(high,"high",1024,nullptr,3,nullptr);
 order += 'S';
}
void loop() {
 delay(10);
 oled.printLine(0,order.c_str());
}
''')
        state = self.wait_for(lambda current: len(current["oled"][0]) == 5)
        self.assertEqual(state["oled"][0], "HSABC")
        self.assertEqual(
            [(entry["name"], entry["priority"]) for entry in state["task_trace"][:5]],
            [("high", 3), ("loopTask", 1), ("first", 0), ("second", 0), ("first", 0)],
        )

    def test_freertos_delayed_high_priority_task_allows_lower_priority_to_run(self):
        self.start('''
#include <MiniCtrlBox.h>
using namespace nspMiniCtrlBox;
COLed oled;
std::string order;
void high(void*) {
 order += 'H';
 vTaskDelay(pdMS_TO_TICKS(80));
 order += 'R';
}
void low(void*) { order += 'L'; }
void setup() {
 xTaskCreate(low,"low",1024,nullptr,0,nullptr);
 xTaskCreate(high,"high",1024,nullptr,3,nullptr);
}
void loop() {
 delay(10);
 oled.printLine(0,order.c_str());
}
''')
        state = self.wait_for(lambda current: len(current["oled"][0]) == 3)
        self.assertEqual(state["oled"][0], "HLR")

    def test_freertos_high_priority_wakeup_interrupts_lower_task_at_checkpoint(self):
        self.start('''
#include <MiniCtrlBox.h>
using namespace nspMiniCtrlBox;
COLed oled;
bool highFinished=false;
void high(void*) {
 vTaskDelay(pdMS_TO_TICKS(60));
 const auto start=millis();
 while(millis()-start<10){}
 highFinished=true;
}
void low(void*) {
 const auto start=millis();
 while (!highFinished && millis()-start<500) {}
 if(highFinished) oled.printLine(0,"resumed");
}
void setup() {
 xTaskCreate(low,"low",1024,nullptr,0,nullptr);
 xTaskCreate(high,"high",1024,nullptr,3,nullptr);
}
void loop() { delay(150); }
''')
        state = self.wait_for(lambda current: current["oled"][0] == "resumed")
        closed = [entry for entry in state["task_trace"] if entry["end_us"] >= 0]
        index = next(i for i in range(1, len(closed)-1)
                     if [entry["name"] for entry in closed[i-1:i+2]] == ["low", "high", "low"])
        before, high, after = closed[index-1:index+2]
        self.assertEqual(before["interrupted_by"], "high")
        self.assertLessEqual(before["end_us"], high["start_us"])
        self.assertGreaterEqual(high["end_us"] - high["start_us"], 8_000)
        self.assertLessEqual(high["end_us"], after["start_us"])

    def test_freertos_task_blinks_without_project_compatibility_code(self):
        self.start('''
#include <MiniCtrlBox.h>
using namespace nspMiniCtrlBox;
CPortExpLoc port;
void blink(void*){
 bool state=false;
 while(1){state=!state;port.setColor(CPortExpLoc::RED0,state);vTaskDelay(pdMS_TO_TICKS(20));}
}
void setup(){port.begin();xTaskCreate(blink,"blink",1024,NULL,1,NULL);}
void loop(){}
''')
        observed = set()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and observed != {False, True}:
            state = self.controller.state()
            self.assertEqual(state["program_error"], "")
            observed.add(state["local"][0])
            time.sleep(.02)
        self.assertEqual(observed, {False, True})

    def test_v612_switch_led_board_native_adapter_and_interrupt_release(self):
        self.start('''
#include <MiniCtrlBox.h>
using namespace nspMiniCtrlBox;
CPortExpRem board; volatile bool changed=false;
void changedISR(){changed=true;}
void setup(){board.begin();board.setInterruptMask(0xff);board.enableInterrupts(changedISR);}
void loop(){if(changed){auto flags=board.freeInterrupts();board.setLEDPortRemain(flags);changed=false;}}
''')
        self.controller.action({"action": "slb_connection", "state": True})
        self.controller.action({"action": "slb_switch", "index": 5, "state": True})
        state = self.wait_for(lambda current: current["slb_led"][5])
        self.assertEqual(state["slb_led"], [False] * 5 + [True] + [False] * 2)

    def test_v612_keypad_native_adapter_builds_and_exposes_outputs(self):
        self.start('''
#include <MiniCtrlBox.h>
using namespace nspMiniCtrlBox;
CKeyPad keypad; COLed oled; volatile bool changed=false;
void keypadISR(){changed=true;}
void setup(){oled.begin();keypad.begin();keypad.setLED(CKeyPad::LEDBMRE | CKeyPad::LEDBMGN,true);keypad.setBeeper(true);keypad.enableInterrupts(keypadISR);}
void loop(){if(changed){oled.printfLine(0,"Key: %c",keypad.getKeyChar());keypad.freeInterrupts();changed=false;}}
''')
        self.assertEqual(self.controller.program.snapshot["keypad_leds"], 0x60)
        self.assertTrue(self.controller.program.snapshot["keypad_beeper"])
        self.controller.action({"action": "keypad_connection", "state": True})
        self.controller.action({"action": "keypad_key", "index": 3, "state": True})
        self.wait_for(lambda state: state["oled"][0] == "Key: A")

    def test_v612_display_geometry_and_oop_led_names_compile(self):
        self.start('''
#include <MiniCtrlBox.h>
using namespace nspMiniCtrlBox;
COLed oled; CPortExpOOPExp board;
void setup(){oled.begin();oled.printfAt(0,2,"%ux%u",oled.getCols(),oled.getRows());board.setLED(CPortExpOOPExp::LEDSW1,true);}
void loop(){}
''')
        self.assertEqual(self.controller.state()["oled"][0], "  21x8")

    def test_twenty_ms_delay_exposes_both_levels_in_each_loop(self):
        self.start('''
#include <MiniCtrlBox.h>
using namespace nspMiniCtrlBox;
CPortExpLoc port;
void setup(){port.begin();}
void loop(){
 port.setColor(CPortExpLoc::RED0,true);delay(20);
 port.setColor(CPortExpLoc::RED0,false);delay(20);
}
''')
        previous = None
        changes = 0
        deadline = time.monotonic() + 1.2
        while time.monotonic() < deadline:
            state = self.controller.state()
            self.assertEqual(state["program_error"], "")
            level = state["local"][0]
            if previous is not None and level != previous:
                changes += 1
            previous = level
            time.sleep(.002)
        self.assertGreaterEqual(changes, 20, "20-ms blink phases were lost or heavily slowed")


if __name__ == "__main__":
    unittest.main()
