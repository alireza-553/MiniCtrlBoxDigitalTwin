"""Browseroberflaeche fuer den MiniCtrlBox-Digitalzwilling (ohne Zusatzpakete)."""

from __future__ import annotations

import json
import argparse
import errno
import socket
from pathlib import Path
import subprocess
import time
from threading import Event, RLock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    from .native_runner import NativeProgram
    from .crossing import CKreuzung
    from .mcb_simulation import (
        CANFrame, CASBActors, CASBSensors, CButton, CCanBus, CEeprom, CKeyPad, COLed,
        CPortExpLoc, CPortExpOOPExp, CPortExpRem, CServo, SimulatedCANNetwork,
    )
except ImportError:
    from native_runner import NativeProgram
    from crossing import CKreuzung
    from mcb_simulation import (
        CANFrame, CASBActors, CASBSensors, CButton, CCanBus, CEeprom, CKeyPad, COLed,
        CPortExpLoc, CPortExpOOPExp, CPortExpRem, CServo, SimulatedCANNetwork,
    )


class SimulationController:
    def __init__(self, project_root=None):
        self.kreuzung = CKreuzung()
        self.program = NativeProgram()
        self.program_path = str(self.program.select_storage(project_root or Path.cwd()))
        self.module_connected = False
        self.slb_connected = False
        self.keypad_connected = False
        self.local = CPortExpLoc()
        self.main_buttons = {"left": CButton(0), "right": CButton(3)}
        self.remote = CPortExpOOPExp()
        self.remote.setInterruptMask(0xFF)
        self.slb = CPortExpRem()
        self.slb.setInterruptMask(0xFF)
        self.keypad = CKeyPad()
        self.display = COLed()
        self.eeprom = CEeprom()
        self.servo = CServo()
        self.servo_angle = 90.0
        self.servo.setMicroseconds(CServo.SERVO1,
                                   self.servo.angleToMicroseconds(self.servo_angle))
        self.sensors = CASBSensors()
        self.actors = CASBActors()
        self.last_can = ""
        network = SimulatedCANNetwork()
        self.can_sender = CCanBus(network=network)
        self.can_receiver = CCanBus(network=network)
        self.can_sender.start()
        self.can_receiver.start()

    def state(self) -> dict:
        scd = self.sensors.getSCD4xData()
        running = self.program.running
        snapshot = self.program.snapshot if running and self.program.snapshot else {}
        pins = snapshot.get("pins", [0] * 8) if self.module_connected else [0] * 8
        remote = snapshot.get("remote", 0) if self.module_connected else 0
        slb = snapshot.get("slb", 0) if self.slb_connected else 0
        keypad_leds = snapshot.get("keypad_leds", 0) if self.keypad_connected else 0
        return {
            "program_running": running,
            "program_path": self.program.project or self.program_path,
            "program_error": self.program.error,
            "program_debug": self.program.debug if running else None,
            "task_trace": snapshot.get("task_trace", []),
            "heap_free": snapshot.get("heap_free", 0),
            "heap_total": snapshot.get("heap_total", 0),
            "task_states": snapshot.get("task_states", []),
            "task_clock_us": snapshot.get("task_clock_us", 0),
            "task_trace_start_us": snapshot.get("task_trace_start_us", 0),
            "task_process_id": getattr(self.program.process, "pid", None) if running else None,
            "module_connected": self.module_connected,
            "slb_connected": self.slb_connected,
            "keypad_connected": self.keypad_connected,
            "phase": "PROGRAM" if running else "OFF",
            "ew": [bool(pins[i]) for i in (0, 1, 4)],
            "ns": [bool(pins[i]) for i in (5, 6, 7)],
            "local": [bool(value) for value in snapshot.get("rgb", [0] * 6)],
            "main_buttons": {
                side: {"down": button.state,
                       "pressed": button.hasButtonPressed(False),
                       "released": button.hasButtonReleased(False)}
                for side, button in self.main_buttons.items()
            },
            "remote_led": [bool(remote & (1 << i)) for i in range(8)],
            "remote_switch": [bool(self.remote.getSwitchState(i)) for i in range(8)],
            "interrupt": self.remote.getInterruptFlag(),
            "slb_led": [bool(slb & (1 << i)) for i in range(8)],
            "slb_switch": [bool(self.slb.getSwitchState(i)) for i in range(8)],
            "slb_interrupt": self.slb.interrupt_flag,
            "keypad_led": [bool(keypad_leds & mask) for mask in (CKeyPad.LEDBMRE, CKeyPad.LEDBMGN)],
            "keypad_key": self.keypad.getKey(),
            "keypad_beeper": bool(snapshot.get("keypad_beeper", False)) if self.keypad_connected else False,
            "oled": snapshot.get("oled", [" " * 21] * 8),
            "project": self.program.eeprom_project if self.program.storage_path else self.eeprom.readProjectName(),
            "eeprom_bytes": self.program.eeprom_memory[:16],
            "servo_angle": self.servo_angle,
            "servo_us": self.servo.microseconds[int(CServo.SERVO1)],
            "temperature": self.sensors.getAHT20Temperature(),
            "humidity": self.sensors.getAHT20Humidity(),
            "co2": scd.ui16CO2,
            "actors": {
                "relais": self.actors.relais,
                "buzzer": self.actors.buzzer,
                "led": self.actors.led,
            },
            "can": self.program.last_can if running else self.last_can,
        }

    def action(self, data: dict) -> None:
        action = data.get("action")
        if action == "twin_restart":
            if self.program.debug:
                raise ValueError("Bitte zuerst die laufende Debugsitzung beenden.")
            project = self.program.project or self.program_path
            restart_program = bool(self.program.project)
            connected = self.module_connected
            slb_connected = self.slb_connected
            keypad_connected = self.keypad_connected
            self.program.stop()
            replacement = SimulationController(project)
            replacement.module_connected = connected
            replacement.slb_connected = slb_connected
            replacement.keypad_connected = keypad_connected
            self.__dict__.update(replacement.__dict__)
            if restart_program:
                self.action({"action": "program_start", "path": project})
            return
        if action == "program_start":
            self.program_path = str(data.get("path") or self.program_path)
            try:
                self.program.start(self.program_path, debug=data.get("debug") is True)
            except (ValueError, OSError, subprocess.SubprocessError) as error:
                self.program.stop()
                self.program.error = str(error)
                raise ValueError(str(error)) from error
            self._program_inputs()
            return
        if action == "program_debug_continue":
            if not self.program.debug or data.get("processId") != self.program.debug["processId"]:
                raise ValueError("Debug-Prozess stimmt nicht überein.")
            self.program.release_debug()
            return
        if action == "program_stop":
            if data.get("processId") and (not self.program.debug or data["processId"] != self.program.debug["processId"]):
                return
            self.program.stop()
            return
        if action in ("on", "off", "next", "remote_led", "local", "oled"):
            raise ValueError("Ausgänge werden ausschließlich vom laufenden Anwenderprogramm gesteuert.")
        if action == "module_connection":
            connected = data.get("state")
            if not isinstance(connected, bool):
                raise ValueError("Verbindungszustand muss true oder false sein")
            self.module_connected = connected
            if connected:
                self.slb_connected = False
                self.keypad_connected = False
                self.slb = CPortExpRem()
                self.slb.setInterruptMask(0xFF)
            if not connected:
                self.kreuzung.off()
                self.remote = CPortExpOOPExp()
                self.remote.setInterruptMask(0xFF)
            self._program_inputs()
            return
        if action == "slb_connection":
            connected = data.get("state")
            if not isinstance(connected, bool):
                raise ValueError("Verbindungszustand muss true oder false sein")
            self.slb_connected = connected
            if connected:
                self.module_connected = False
                self.keypad_connected = False
                self.kreuzung.off()
                self.remote = CPortExpOOPExp()
                self.remote.setInterruptMask(0xFF)
            else:
                self.slb = CPortExpRem()
                self.slb.setInterruptMask(0xFF)
            self._program_inputs()
            return
        if action == "keypad_connection":
            connected = data.get("state")
            if not isinstance(connected, bool):
                raise ValueError("Verbindungszustand muss true oder false sein")
            self.keypad_connected = connected
            if connected:
                self.module_connected = False
                self.slb_connected = False
                self.kreuzung.off()
                self.remote = CPortExpOOPExp()
                self.remote.setInterruptMask(0xFF)
                self.slb = CPortExpRem()
                self.slb.setInterruptMask(0xFF)
            else:
                self.keypad = CKeyPad()
            self._program_inputs()
            return
        if action in ("on", "off", "next", "remote_led", "remote_switch") and not self.module_connected:
            raise ValueError("Kreuzungsmodul ist nicht mit MiniCtrlBox verbunden.")
        if action == "slb_switch" and not self.slb_connected:
            raise ValueError("SwitchLEDBoard ist nicht mit MiniCtrlBox verbunden.")
        if action == "keypad_key" and not self.keypad_connected:
            raise ValueError("Tastaturmodul ist nicht mit MiniCtrlBox verbunden.")
        if action == "main_buttons":
            states = data.get("states")
            if (not isinstance(states, dict) or set(states) != {"left", "right"}
                    or any(type(value) is not bool for value in states.values())):
                raise ValueError("Beide Tasterzustände müssen als left/right mit true oder false angegeben werden")
            for side, pressed in states.items():
                if pressed:
                    self.main_buttons[side].simulatePress()
                else:
                    self.main_buttons[side].simulateRelease()
        elif action == "main_button":
            side = data.get("side")
            if side not in self.main_buttons:
                raise ValueError("Unbekannter MiniCtrlBox-Taster")
            button = self.main_buttons[side]
            if data.get("state"):
                button.simulatePress()
            else:
                button.simulateRelease()
        elif action == "main_button_reset":
            for button in self.main_buttons.values():
                button.resetPressedFlag()
                button.resetReleasedFlag()
        elif action == "remote_switch":
            self.remote.simulateSwitch(self._index(data, 4), bool(data.get("state")))
        elif action == "slb_switch":
            self.slb.simulateSwitch(self._index(data, 8), bool(data.get("state")))
        elif action == "keypad_key":
            self.keypad.simulateKey(self._index(data, 16), bool(data.get("state")))
        elif action == "eeprom":
            self.eeprom.writeProjectName(str(data.get("text", "")))
            self.program.write_project_name(str(data.get("text", "")))
        elif action == "servo":
            self.servo_angle = max(0.0, min(180.0, float(data.get("angle", 0))))
            self.servo.setMicroseconds(CServo.SERVO1,
                                       self.servo.angleToMicroseconds(self.servo_angle))
        elif action == "sensors":
            temperature = float(data.get("temperature", 20))
            humidity = float(data.get("humidity", 50))
            co2 = int(data.get("co2", 400))
            self.sensors.simulateAHT20(temperature, humidity)
            self.sensors.simulateSCD4x(co2, temperature, humidity)
        elif action == "actor":
            name, value = str(data.get("name")), bool(data.get("state"))
            setters = {
                "relais": self.actors.setRelais,
                "buzzer": self.actors.setBuzzer,
                "led": self.actors.setLED,
            }
            if name not in setters:
                raise ValueError("Unbekannter Aktor")
            setters[name](value)
        elif action == "can":
            payload = str(data.get("text", "")).encode("utf-8")
            if len(payload) > 8:
                raise ValueError("Eine CAN-Nachricht darf maximal 8 UTF-8-Bytes enthalten.")
            identifier = data.get("identifier", 0x1A)
            identifier = int(identifier, 0) if isinstance(identifier, str) else int(identifier)
            if self.program.running:
                self.program.send_can(identifier, payload)
            elif self.can_sender.transmit(CANFrame(identifier, payload)):
                frame = self.can_receiver.receive(10)
                self.last_can = frame.data.decode("utf-8", errors="replace") if frame else ""
            else:
                self.last_can = "Fehler"
        else:
            raise ValueError("Unbekannte Aktion")
        self._program_inputs()

    def _program_inputs(self):
        self.program.inputs(self.main_buttons["left"].state, self.main_buttons["right"].state,
                            self.remote.getSwitchState(), self.module_connected,
                            self.slb.getSwitchState(), self.slb_connected,
                            self.keypad.getKey(), self.keypad_connected)

    @staticmethod
    def _index(data: dict, size: int) -> int:
        index = int(data.get("index", -1))
        if not 0 <= index < size:
            raise ValueError("Ungueltiger Port")
        return index


HTML = r"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>MiniCtrlBox – digitaler Zwilling</title>
<style>
:root{font-family:system-ui,sans-serif;color:#e8edf2;background:#111820;scrollbar-gutter:stable}body{margin:0;padding:20px}
h1{margin:0 0 16px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:16px}
.card{background:#1c2732;border:1px solid #34495e;border-radius:12px;padding:16px;box-shadow:0 4px 14px #0005}
button,input{font:inherit}.buttons{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}
button{background:#2878bd;color:white;border:0;border-radius:7px;padding:8px 13px;cursor:pointer}button:hover{background:#3791db}
.phase{font-size:1rem;font-weight:600;color:#72c5ff;margin-bottom:16px}
.module-card{grid-column:1/-1;min-width:0}.module-layout{display:grid;grid-template-columns:minmax(0,680px) minmax(180px,1fr);gap:28px;align-items:start}.module-layout>div{min-width:0}
.module{position:relative;aspect-ratio:680/440;width:100%;border-radius:6px;background:linear-gradient(120deg,#e4dfd2,#f6f0df 45%,#d7cebb);box-shadow:0 12px 0 #bc7d30,0 17px 18px #0005;color:#3a342a;margin:0 0 22px}
.module:before{content:"";position:absolute;left:-10px;top:28%;height:48%;width:10px;background:repeating-linear-gradient(#302a22 0 9px,#b89a6b 9px 12px);border-radius:3px 0 0 3px}
.screw{position:absolute;width:2.5%;aspect-ratio:1;border-radius:50%;background:linear-gradient(135deg,#34332e,#b6b1a2 45%,#36342d 50%,#c0baaa 58%,#38362f);box-shadow:0 0 0 2px #b9b1a0}.tl{left:2%;top:3%}.tr{right:2%;top:3%}.bl{left:2%;bottom:3%}.br{right:2%;bottom:3%}
.board-lamp{position:absolute;width:4.6%;aspect-ratio:1;border-radius:50%;padding:0;min-width:0;border:2px solid #8e8574;transform:translate(-50%,-50%);box-shadow:inset 2px 2px 5px #0009,1px 2px 2px #fff9;background:var(--off)}
.board-lamp.red{--off:#590e14;--lit:#ff303a}.board-lamp.yellow{--off:#82520b;--lit:#ffc127}.board-lamp.green{--off:#123d24;--lit:#40e66e}.board-lamp.orange{--off:#885209;--lit:#ffa51f}.board-lamp.blue{--off:#183e65;--lit:#53afff}
.board-lamp.small{width:3.1%}.board-lamp.indicator{width:2.5%}.board-lamp.on{background:var(--lit);box-shadow:inset 1px 1px 3px #fff8,0 0 14px var(--lit)}button.board-lamp:hover{background:var(--lit)}button.board-lamp:focus-visible,.module-key:focus-visible{outline:3px solid #1166bf;outline-offset:4px}
.module-label{position:absolute;font-size:clamp(9px,1.1vw,13px);font-weight:600;letter-spacing:.02em;white-space:nowrap}.module-key{position:absolute;left:80%;width:5.5%;aspect-ratio:1;border-radius:50%;padding:0;transform:translate(-50%,-50%);border:1px solid #a45215;background:radial-gradient(circle at 30% 25%,#ffb052,#ff8c27 65%,#da6718);box-shadow:0 1px 2px #382716;color:#452c0d;font-size:clamp(9px,1.3vw,14px);font-weight:700;touch-action:none;user-select:none}
.module-key:hover:not(:disabled){filter:brightness(1.08)}.module-key[aria-pressed=true]{background:#cc5f0b;box-shadow:inset 1px 2px 4px #572809}.module-help{color:#aab7c4;font-size:.9rem;line-height:1.6}.module-help strong{color:#e8edf2}.module-controls h3{margin-top:0}.module-controls input[type=number]{width:95px}
@media(max-width:780px){.module-layout{grid-template-columns:minmax(0,1fr)}.module-controls{min-width:0}.grid{grid-template-columns:minmax(0,1fr)}body{padding:12px}.card{padding:14px;min-width:0}.module-label{font-size:10px}.buttons input{min-width:0;max-width:100%;box-sizing:border-box}.oled{overflow-x:auto}}
.ports{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.port{background:#273747;border-radius:8px;padding:8px;text-align:center}
.led{width:25px;height:25px;border-radius:50%;background:#333;margin:5px auto}.led.on{background:#2ee46a;box-shadow:0 0 10px #2e6}
.rgb{width:35px;height:35px;border-radius:50%;margin:8px auto;border:1px solid #667}
.oled{background:#031307;color:#79ff89;font:14px monospace;white-space:pre;min-height:125px;padding:10px;border-radius:6px}
label{display:block;margin:7px 0}input[type=text],input[type=number]{background:#111820;color:#fff;border:1px solid #526476;border-radius:5px;padding:7px}
.status{color:#8ed2ff}small{color:#aab7c4}
.main-layout{grid-template-columns:minmax(0,420px) minmax(0,1fr);gap:36px}.main-unit{position:relative;width:100%;aspect-ratio:1;margin:28px 0 35px;border-radius:7px;background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' opacity='.25' filter='url(%23n)'/%3E%3C/svg%3E"),linear-gradient(130deg,#637d99,#455f7c 55%,#748ba1);box-shadow:inset 0 0 0 1px #a2adb5,0 10px 0 #394657,0 15px 20px #0006}
.main-unit .screw{width:3.3%}
.can-socket{position:absolute;top:-7%;height:7%;width:12%;border-radius:7px 7px 0 0;background:repeating-linear-gradient(0deg,#5d4936 0 2px,#c2a281 2px 4px);box-shadow:inset 4px 0 5px #0006}.can-socket.first{left:23%}.can-socket.second{left:59%}
.expansion-socket{position:absolute;right:-5%;top:50%;transform:translateY(-50%);width:5%;height:48%;background:repeating-linear-gradient(0deg,#c6aa7c 0 4px,#74583e 4px 6px);border-radius:0 6px 6px 0;box-shadow:2px 0 0 #292825}
.main-unit .unit-oled{position:absolute;left:32%;top:38%;width:34%;height:18%;min-height:0;margin:0;padding:2px;box-sizing:border-box;border-radius:1px;border:2px solid #242322;background:linear-gradient(130deg,#1e1118,#100e14);color:#b7e6ff;box-shadow:0 0 0 2px #a99478;overflow:hidden;font:6px/1.1 monospace;white-space:pre}
.unit-rgb{position:absolute;left:74%;width:5.5%;aspect-ratio:1;border-radius:50%;transform:translate(-50%,-50%);background:var(--rgb,#262827);border:2px solid #b8a98d;box-shadow:inset 1px 2px 4px #000,1px 1px 2px #222}.unit-rgb.on{box-shadow:inset 1px 1px 3px #fffa,0 0 13px var(--rgb)}
.main-unit .module-key{width:7%;top:69%;font-size:0}.main-unit .key-left{left:19%}.main-unit .key-right{left:80%}
.main-chord{position:absolute;left:50%;transform:translateX(-50%);top:80%;width:24%;min-width:42px;border:1px solid #a45215;background:#ff982f;color:#38220b;touch-action:none;user-select:none}.main-chord[aria-pressed=true]{background:#b95b11;color:#fff;box-shadow:inset 0 2px 4px #0006}.main-chord:focus-visible{outline:2px solid #8ed2ff;outline-offset:3px}
.main-controls h3{margin-top:0}.main-controls .buttons{align-items:center}
@media(max-width:780px){.main-layout{grid-template-columns:minmax(0,1fr)}.main-unit{max-width:420px;margin-left:auto;margin-right:auto}.main-unit .unit-oled{font-size:clamp(4px,1.45vw,6px)}}
body{max-width:1400px;margin:auto}.tabs{display:flex;gap:6px;border-bottom:1px solid #34495e;margin-bottom:24px}.tabs button{background:transparent;color:#aab7c4;padding:12px 20px;border-radius:7px 7px 0 0;border-bottom:3px solid transparent}.tabs button:hover{background:#1c2732;color:#fff}.tabs button[aria-selected=true]{color:#8ed2ff;background:#1c2732;border-bottom-color:#72c5ff}.tabs button:focus-visible{outline:2px solid #72c5ff;outline-offset:-4px}
[hidden]{display:none!important}.modules-grid,.settings-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}.unit-card{min-width:0;padding:24px}.unit-card h2{display:flex;align-items:center;gap:10px;font-size:1.1rem;margin:0 0 18px}.module-badge{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:7px;background:#34495e;color:#b9dfff;font-size:.9rem}.unit-stage{min-height:410px;display:flex;align-items:center;justify-content:center;padding:10px 4px}.unit-stage .main-unit{max-width:340px;flex-shrink:0}.unit-stage .module{max-width:560px}.unit-stage .unit-oled{font-size:5px}.settings-grid .card{min-width:0}.settings-grid .ports{max-width:none}.settings-grid input[type=text]{min-width:0;max-width:100%;box-sizing:border-box}.settings-grid .module-controls h3{margin-top:0}
@media(max-width:780px){.modules-grid,.settings-grid{grid-template-columns:minmax(0,1fr)}.unit-card{padding:18px}.unit-stage{min-height:0;padding:10px 0}.unit-stage .main-unit{max-width:340px}.unit-stage .unit-oled{font-size:clamp(4px,1.2vw,5px)}.tabs{margin-bottom:16px}.tabs button{flex:1;padding:12px}}
.modules-grid{align-items:start}.module-settings{min-height:410px}.module-settings h3{margin-top:0}.module-settings .ports{max-width:none}.module-settings input[type=text]{min-width:0;max-width:100%;box-sizing:border-box}.module-settings details{border-top:1px solid #34495e;margin-top:22px;padding-top:16px}.module-settings summary{cursor:pointer;color:#b9dfff;padding:5px 0;font-weight:600}.extra-settings{padding-top:18px}.extra-settings h3:not(:first-child){margin-top:24px}.unit-card>.tabs{margin-bottom:18px}.unit-card>.tabs button[aria-selected=true]{background:#273747}.unit-card>.tabs button{padding:10px 16px}
@media(max-width:780px){.module-settings{min-height:0}}
.connection-toolbar{display:flex;align-items:center;flex-wrap:wrap;gap:10px;padding:10px 14px;margin-bottom:18px;border:1px solid #34495e;border-radius:10px;background:#17222c;color:#aab7c4;font-size:.85rem}.connection-source{font-weight:650;color:#e1eaf1;white-space:nowrap}.connection-arrow{color:#718393}.connection-options{display:flex;flex-wrap:wrap;gap:6px}.connection-option{display:flex;align-items:center;gap:10px;padding:7px 11px;border:1px solid #3c4c5b;border-radius:7px;background:#202d39;color:#c7d3dd;font-size:.82rem;white-space:nowrap}.connection-state{font-size:.7rem;color:#8c9dab;display:inline-flex;align-items:center;gap:5px}.connection-state:before{content:"";width:5px;height:5px;border-radius:50%;background:#71818f}.connection-option[aria-pressed=true]{background:#173e35;border-color:#419c7f;color:#c8f8e6}.connection-option[aria-pressed=true] .connection-state{color:#8ee9c2}.connection-option[aria-pressed=true] .connection-state:before{background:#7de2b7;box-shadow:0 0 5px #7de2b74d}.connection-option:focus-visible{outline:2px solid #8ed2ff;outline-offset:2px}.connection-layout{position:relative}
.module:before{display:none}.module-input{position:absolute;left:-10px;top:28%;height:48%;width:10px;background:repeating-linear-gradient(#302a22 0 9px,#b89a6b 9px 12px);border-radius:3px 0 0 3px}.module-link-status{font-size:.85rem;color:#aab7c4;margin:-8px 0 16px}.linked .module-link-status{color:#8ee9c2}.unlinked .board-lamp{filter:saturate(.35)}button:disabled,input:disabled{cursor:not-allowed;opacity:.45}.board-lamp:disabled:hover{background:var(--off)}.module-key:disabled{opacity:1}.module-key:disabled:hover{background:radial-gradient(circle at 30% 25%,#ffb052,#ff8c27 65%,#da6718)}
@media(max-width:520px){.connection-toolbar{gap:8px;padding:10px}.connection-options{width:100%}.connection-option{flex:1;justify-content:space-between}}
.unit-stage{height:450px;min-height:0;box-sizing:border-box}.unit-stage .main-unit,.unit-stage .module{margin:28px 0 35px}.module-input{top:50%;transform:translateY(-50%)}#module-1 .unit-stage{justify-content:flex-end}#module-2 .unit-stage{justify-content:flex-start}
@media(max-width:780px){.unit-stage{height:auto;padding-left:8px;padding-right:18px}#module-1 .unit-stage,#module-2 .unit-stage{justify-content:center}.unit-stage .main-unit,.unit-stage .module{margin-top:28px;margin-bottom:24px}}

.coupled-card{padding:24px;border-color:#3f977d;min-width:0}.coupled-card>h2{font-size:1.15rem;margin:0 0 18px}.assembly-stage{padding:36px 8px 26px}.assembly-rig{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.5454545fr);gap:3.78007%;align-items:center;width:100%;max-width:1020px;margin:auto}.assembly-rig.slb-coupling{grid-template-columns:minmax(0,1fr) minmax(0,1.45fr);gap:3.72%;max-width:1020px}.assembly-rig .main-unit,.assembly-rig .module{width:100%;margin:0;max-width:none;min-width:0}.assembly-rig .main-unit{container-type:inline-size}.assembly-rig .unit-oled{font-size:1.7cqw}.assembly-rig .module-input{width:3.235294%;left:-3.235294%;box-shadow:0 0 0 1px #80d2b4}.assembly-rig .expansion-socket{box-shadow:0 0 0 1px #80d2b4}.assembly-rig .module-label{font-size:clamp(5px,.9vw,12px)}.assembly-rig .module-key{font-size:clamp(6px,1vw,13px)}.assembly-rig .main-unit .module-key{font-size:0}.assembly-settings{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:28px}.assembly-settings>section{min-width:0}.assembly-settings>section>h3{color:#8ee9c2;margin-top:0}.assembly-settings .module-settings{min-height:0}
@media(max-width:780px){.coupled-card{padding:18px}.assembly-stage{padding:28px 0 20px}.assembly-settings{grid-template-columns:minmax(0,1fr)}}
.street-scene{position:relative;width:100%;max-width:900px;aspect-ratio:760/460;margin:16px auto 24px;overflow:hidden;border-radius:12px;background:radial-gradient(ellipse at 20% 20%,#75935c,#4b6c42);box-shadow:inset 0 0 45px #17392477;container-type:inline-size}.road{position:absolute;background:#414951;box-shadow:0 0 0 5px #bfc1b9,0 0 0 9px #6f7975}.road.horizontal{left:0;top:38%;width:100%;height:24%}.road.vertical{left:39%;top:0;width:22%;height:100%}.lane{position:absolute;opacity:.85}.lane.horizontal{left:0;top:49.5%;width:100%;height:1%;background:repeating-linear-gradient(90deg,#eee9ca 0 4%,transparent 4% 8%)}.lane.vertical{left:49.5%;top:0;height:100%;width:.7%;background:repeating-linear-gradient(0deg,#eee9ca 0 18px,transparent 18px 36px)}.junction{position:absolute;left:39%;top:38%;width:22%;height:24%;background:#414951}.crosswalk{position:absolute;background:repeating-linear-gradient(90deg,#f0eee3 0 9%,transparent 9% 17%)}.crosswalk.north{left:40%;top:29%;width:20%;height:5%}.crosswalk.south{left:40%;top:67%;width:20%;height:5%}.crosswalk.west{left:31%;top:39%;width:4%;height:22%;background:repeating-linear-gradient(0deg,#f0eee3 0 9%,transparent 9% 17%)}.crosswalk.east{left:65%;top:39%;width:4%;height:22%;background:repeating-linear-gradient(0deg,#f0eee3 0 9%,transparent 9% 17%)}
.street-signal{position:absolute;width:5.5%;z-index:2;filter:drop-shadow(5px 7px 4px #0006)}.street-signal:after{content:"";position:absolute;left:44%;top:100%;width:12%;height:35%;background:linear-gradient(90deg,#737a7e,#d2d7d6,#747c7c)}.signal-housing{padding:12% 15%;border:2px solid #444a4c;border-radius:10px;background:linear-gradient(90deg,#171d21,#30383b 55%,#13191c);display:grid;gap:7px}.street-lamp{position:relative;aspect-ratio:1;border-radius:50%;background:var(--dim);box-shadow:inset 0 4px 5px #000c;border-top:3px solid #0b1012}.street-lamp.red{--dim:#4b1b1f;--lit:#ff383d}.street-lamp.yellow{--dim:#504421;--lit:#ffd343}.street-lamp.green{--dim:#123b2c;--lit:#35ef88}.street-lamp.on{background:var(--lit);box-shadow:0 0 17px var(--lit),inset 0 0 7px #fff8}.street-lamp:after{content:"";position:absolute;inset:0;border-radius:50%;background:radial-gradient(#fff2 1px,transparent 1px) 0 0/3px 3px}.street-label{position:absolute;font-size:clamp(9px,1.3cqw,14px);font-weight:600;color:white;text-shadow:0 1px 3px #000;background:#16362b99;padding:5px 8px;border-radius:5px}.traffic-toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.traffic-toolbar .phase{margin:0}.traffic-toolbar .buttons{margin:0}.street-scene.inactive{filter:saturate(.35)}
@media(max-width:520px){.signal-housing{border-width:1px;border-radius:4px;gap:2px}.street-lamp{border-top-width:1px}.street-label{font-size:8px;padding:3px}.traffic-toolbar .buttons{gap:5px}.traffic-toolbar button{padding:7px 9px}}
.street-signal.pedestrian{width:5.5%}.pedestrian .street-lamp{display:block;width:100%;padding:0;background:#11191b;color:var(--dim);border:0;border-top:3px solid #0b1012;box-shadow:inset 0 2px 5px #000c}.pedestrian .street-lamp:hover{background:#1a2427}.pedestrian .street-lamp.on{color:var(--lit);background:#11191b;box-shadow:0 0 10px color-mix(in srgb,var(--lit) 25%,transparent)}.pedestrian .street-lamp svg{display:block;width:90%;height:90%;margin:5%;fill:currentColor;stroke:currentColor;stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round}.pedestrian .street-lamp.on svg{filter:drop-shadow(0 0 3px var(--lit))}.pedestrian .street-lamp:disabled{opacity:1;cursor:not-allowed}.pedestrian-note{display:block;margin:14px 0 0;color:#aab7c4;line-height:1.5}
.module-visual{position:relative;width:100%;max-width:560px;aspect-ratio:680/440;margin:28px 0 35px;min-width:0}.module-visual>.module{width:100%;margin:0!important}.visual-switch{position:absolute;right:0;top:-34px;display:flex;gap:3px;background:#111820;border:1px solid #526476;border-radius:6px;padding:2px;z-index:3}.visual-switch button{font-size:11px;padding:4px 9px;background:transparent;color:#aab7c4;border-radius:4px}.visual-switch button[aria-pressed=true]{background:#2878bd;color:white}.inline-traffic{width:100%;height:100%}.inline-traffic .street-scene{width:100%;height:100%;max-width:none;aspect-ratio:auto;margin:0;border-radius:6px}.inline-traffic .street-label{font-size:clamp(4px,1.5cqw,12px);padding:.7cqw 1cqw}.assembly-rig>.module-visual{width:100%;max-width:none;margin:0}.module-visual .module-input{z-index:2}.program-path,.main-controls input[type=text]{width:100%;box-sizing:border-box}.program-banner{color:#aab7c4;margin:0 0 14px;font-size:.9rem;overflow-wrap:anywhere}#program-status{white-space:pre-wrap;overflow-wrap:anywhere}.visual-switch button:focus-visible{outline:2px solid #8ed2ff;outline-offset:1px}.pedestrian .street-lamp{cursor:default}
@media(max-width:780px){.module-visual{margin-top:34px;margin-bottom:24px}.assembly-rig .visual-switch{top:-28px}.assembly-rig .visual-switch button{font-size:9px;padding:3px 6px}}
.direction-arrow{position:absolute;fill:none;stroke:#f4f0d9;stroke-width:3;stroke-linecap:round;stroke-linejoin:round;opacity:.85}.direction-arrow.east{left:7%;top:53%;width:13%;height:5%}.direction-arrow.north{left:53%;top:82%;width:4%;height:12%}.stop-line{position:absolute;background:#f4f0d9}.stop-line.west{left:28.5%;top:51%;width:.7%;height:10%}.stop-line.south{left:51%;top:74%;width:9%;height:1%}
.street-signal.pair-highlight .signal-housing{outline:2px solid #b9dfff;outline-offset:3px}.street-signal:focus{outline:none}
.traffic-pair{position:absolute;width:12.5%;z-index:2}.traffic-pair:before{content:"";position:absolute;left:22%;top:38%;width:56%;height:4px;background:linear-gradient(#d2d7d6,#737a7e);box-shadow:0 2px 3px #0005;z-index:1}.traffic-pair>.street-signal.vehicle{position:relative;left:0;top:0;width:44%}.traffic-pair>.street-signal.pedestrian{left:56%;top:0;width:44%}.traffic-pair>.street-signal.pedestrian:after{display:none}
.main-unit{container-type:inline-size}.main-unit .unit-oled{left:16%;top:32%;width:54%;height:32%;padding:1px;border-width:1px;font-size:3.2cqw;line-height:1.1;cursor:zoom-in;text-align:left}.main-unit .unit-oled:focus-visible{outline:2px solid #8ed2ff;outline-offset:4px}#oled-zoom{background:#1c2732;color:#e8edf2;border:1px solid #526476;border-radius:12px;padding:20px;max-width:calc(100vw - 64px)}#oled-zoom::backdrop{background:#0009}.oled-zoom-header{display:flex;justify-content:space-between;align-items:center;gap:24px;margin-bottom:16px}.oled-zoom-header h2{font-size:1.1rem;margin:0}#oled-zoom-text{margin:0;padding:18px;background:#071016;color:#b7e6ff;border:2px solid #36434e;border-radius:4px;white-space:pre;font:clamp(12px,3.2vw,24px)/1.25 monospace;min-height:10em}
.slb-visual{position:relative;width:min(100%,560px);margin:auto;container-type:inline-size}.slb-visual>.module-input{z-index:2;width:3.2%;left:-3.2%;height:44%;background:repeating-linear-gradient(0deg,#bfc0b9 0 5px,#73766f 5px 8px)}.assembly-rig>.slb-visual{width:100%;max-width:none;margin:0}.slb-board{position:relative;width:100%;aspect-ratio:29/20;border-radius:8px;background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='100' height='100'%3E%3Cfilter id='n'%3E%3CfeTurbulence baseFrequency='.72' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' opacity='.22' filter='url(%23n)'/%3E%3C/svg%3E"),linear-gradient(135deg,#aeb4b7,#70787d 48%,#c2c6c8);box-shadow:inset 0 0 0 2px #d7dcdf,0 8px 0 #3d464d,0 13px 20px #0006}.slb-board:before{content:"SwitchLEDBoard";position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);font-size:6.2cqw;font-weight:800;letter-spacing:.02em;color:#361c20;opacity:.92;white-space:nowrap}.slb-column{position:absolute;left:29%;right:11%;height:12%;display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:2%;align-items:center}#slb-switches{top:15%}#slb-leds{top:70%}.slb-led{width:65%;max-width:28px;aspect-ratio:1;border-radius:50%;margin:auto;background:var(--dim);border:2px solid #c1b9a7;box-shadow:inset 2px 2px 5px #000b}.slb-led.on{background:var(--lit);box-shadow:inset 1px 1px 3px #fff9,0 0 15px var(--lit)}.slb-led.red{--dim:#56171a;--lit:#ff3038}.slb-led.yellow{--dim:#70550d;--lit:#ffd12d}.slb-led.green{--dim:#153e27;--lit:#3aeb7c}.slb-led.blue{--dim:#174060;--lit:#42b7ff}.slb-switch{position:relative;width:100%;max-width:42px;aspect-ratio:4/5;height:auto;margin:auto;padding:0;background:none!important;border:0;border-radius:8px;box-shadow:none;isolation:isolate;cursor:pointer;touch-action:manipulation}.slb-switch svg{display:block;width:100%;height:100%;overflow:visible;filter:drop-shadow(0 2px 1px #0005)}.slb-toggle-lever{transform-origin:32px 42px;transform:rotate(-7deg);transition:transform .16s cubic-bezier(.2,.8,.25,1)}.slb-switch[aria-pressed=true] .slb-toggle-lever{transform:scaleY(-1) rotate(-7deg)}.slb-switch:hover:not(:disabled) svg{filter:drop-shadow(0 2px 2px #0007) brightness(1.1)}.slb-switch:focus-visible{outline:2px solid #8ed2ff;outline-offset:3px}.slb-switch:disabled{opacity:.65}@media(prefers-reduced-motion:reduce){.slb-toggle-lever{transition:none}}.slb-labels{display:flex;justify-content:space-between;color:#aab7c4;font-size:.85rem;margin-top:18px}
.assembly-rig>.slb-visual .slb-labels{display:none}
.unlinked .slb-board,.unlinked .keypad-board{filter:saturate(.3)}.keypad-board{width:min(100%,390px);border-radius:9px;background:linear-gradient(145deg,#546370,#2e3942);box-shadow:inset 0 0 0 2px #82909a,0 12px 0 #202930,0 17px 20px #0006;padding:34px;box-sizing:border-box}.keypad-indicators{display:flex;justify-content:center;gap:30px;margin-bottom:24px}.keypad-indicator{width:24px;aspect-ratio:1;border-radius:50%;background:#232829;border:2px solid #9ea7a9}.keypad-indicator.red.on{background:#ff3840;box-shadow:0 0 14px #ff3840}.keypad-indicator.green.on{background:#3bea79;box-shadow:0 0 14px #3bea79}.keypad-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.keypad-key{aspect-ratio:1;border-radius:8px;background:#172027;border:1px solid #95a1a8;color:#edf5f7;font-weight:700;box-shadow:0 4px 0 #0b1014}.keypad-key[aria-pressed=true]{transform:translateY(3px);box-shadow:0 1px 0 #0b1014;background:#2878bd}.keypad-beeper{text-align:center;margin-top:20px;color:#aab7c4}.keypad-beeper.on{color:#ffd76b;text-shadow:0 0 8px #ffd76b}
.keypad-visual{position:relative;width:min(100%,390px);aspect-ratio:3/4;container-type:inline-size}.keypad-visual>.module-input{height:48%;z-index:2}.keypad-visual>.keypad-board{width:100%;height:100%;padding:8.5%;display:flex;flex-direction:column;gap:5cqw}.keypad-visual .keypad-indicators{margin:0;gap:8cqw}.keypad-visual .keypad-indicator{width:6cqw}.keypad-visual .keypad-grid{flex:1;min-height:0;gap:3cqw;grid-template-rows:repeat(4,minmax(0,1fr))}.keypad-visual .keypad-key{aspect-ratio:auto;padding:0;min-width:0;font-size:clamp(9px,4cqw,16px)}.keypad-visual .keypad-beeper{margin:0;font-size:clamp(8px,4cqw,16px)}#module-4 .keypad-stage{height:auto;min-height:0;padding:18px 12px 28px}.assembly-rig.keypad-coupling{grid-template-columns:minmax(0,1fr) minmax(0,.75fr);gap:4.07%;max-width:840px}.assembly-rig>.keypad-visual{width:100%;max-width:none;margin:0}

/* Fit the widest pair while keeping the same MiniCtrlBox size for every connection. */
.connection-layout{container:module-layout / inline-size}
.connection-layout>*{
 --main-unit-size:min(340px,calc((100cqw - 140px)/2),calc((100cqw - 66px)/2.775455));
}
.unit-stage .main-unit{width:var(--main-unit-size);max-width:none}
.assembly-rig,.assembly-rig.slb-coupling,.assembly-rig.keypad-coupling{--partner-ratio:1.5454545;--connector-gap:.1;grid-template-columns:var(--main-unit-size) minmax(0,calc(var(--main-unit-size) * var(--partner-ratio)));gap:calc(var(--main-unit-size) * var(--connector-gap));width:fit-content;max-width:100%}
.assembly-rig.slb-coupling{--partner-ratio:1.45;--connector-gap:.0964}
.assembly-rig.keypad-coupling{--partner-ratio:.75;--connector-gap:.0742647}
/* Button centres are at 19% and 80%; the OLED is centred at their midpoint. */
.main-unit .unit-oled{left:22.5%}
.main-unit .unit-rgb{left:85%}

@container module-layout (max-width:710px){
 .connection-layout>*{--main-unit-size:min(340px,max(0px,calc(100cqw - 118px)))}
 .assembly-rig,.assembly-rig.slb-coupling,.assembly-rig.keypad-coupling{
  grid-template-columns:minmax(0,1fr);width:100%;max-width:530px;gap:52px;justify-items:center;
 }
 .assembly-rig .main-unit{width:var(--main-unit-size)}
 .assembly-rig>.keypad-visual{max-width:390px}
 .assembly-stage{padding-inline:36px}
}
.task-schedule{margin:0 0 18px;padding:12px 14px;border:1px solid #34495e;border-radius:10px;background:#17222c;color:#e1eaf1}
.task-schedule summary{cursor:pointer;font-weight:650}
.task-schedule p{margin:.65em 0;color:#aab7c4;font-size:.85rem}
.task-controls{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;margin:10px 0}
.task-controls label{display:flex;align-items:center;gap:7px}
.task-controls select,.task-controls button{font:inherit;padding:5px 9px;color:#e1eaf1;background:#202d39;border:1px solid #51677b;border-radius:6px}
.task-controls button[aria-pressed=true]{border-color:#ffd376}
.task-legend{display:flex;flex-wrap:wrap;gap:6px 14px}
.task-legend span::before{content:"";display:inline-block;width:.72em;height:.72em;margin-right:.4em;border-radius:2px;background:var(--swatch)}
.task-grid{overflow-x:auto;padding-bottom:6px}
.task-grid:focus-visible{outline:2px solid #8ed2ff;outline-offset:2px}
.task-chart{padding-right:2rem;font-size:.85rem}
.task-lane,.task-axis{display:grid;grid-template-columns:minmax(6rem,23%) minmax(0,1fr)}
.task-label{background:#202d39;border:1px solid #465b70;border-right:0;border-top:0;padding:6px 10px;overflow-wrap:anywhere}
.task-lane:first-child .task-label,.task-lane:first-child .task-track{border-top:1px solid #465b70}
.task-priority{display:block;color:#b4c6d9;font-size:.75rem}
.task-track{position:relative;overflow:hidden;min-height:2rem;border:1px solid #465b70;border-top:0;background:#121e28}
.task-track::after{content:"";position:absolute;inset:0;pointer-events:none;background:linear-gradient(90deg,transparent calc(100% - 1px),#51677b 0) 0 0/var(--tick-width) 100%}
.task-period{position:absolute;inset-block:3px;min-width:1px;background:#8ccbc4}
.task-period.task-main{background:#8eacc8}
.task-period.task-idle{min-width:0;background:#64778d}
.task-period.interrupted{box-shadow:inset -3px 0 #ffd376;z-index:1}
.task-unrecorded{position:absolute;inset-block:0;left:0;background:repeating-linear-gradient(135deg,#263646 0 4px,#1c2b39 4px 8px)}
.task-ticks{container-type:inline-size;position:relative;height:1.65rem;margin-top:4px;color:#b4c6d9;font-variant-numeric:tabular-nums}
.task-tick{position:absolute;transform:translateX(-50%);white-space:nowrap;font-size:.75rem}
/* Keep the time window endpoints readable in a split editor. */
@container (max-width:14rem) {
 .task-tick:nth-child(even) {display:none}
}
@container (max-width:7rem) {
 .task-tick:nth-child(3) {display:none}
}
/* Decorative extension cable follows the actual sockets, including stacked modules. */
.assembly-stage{position:relative}
.assembly-rig,.assembly-rig.slb-coupling,.assembly-rig.keypad-coupling{--connector-gap:.23}
.module-cable{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;overflow:visible;z-index:3}
.module-cable[hidden]{display:none}
.module-cable path{fill:none;stroke-linecap:round;stroke-linejoin:round}
.module-cable .cable-edge{stroke:#0b1118;stroke-width:14}
.module-cable .cable-body{stroke:#8198aa;stroke-width:10}
.module-cable .cable-stripe{stroke:#c6d3da;stroke-width:2;stroke-dasharray:3 5}
.module-cable .cable-plug{fill:#293f4c;stroke:#a6bfcb;stroke-width:2;rx:3}

/* Dashboard */
:root {
 color-scheme:dark;
 --page:#0b1019; --surface:#131c29; --field:#0e1622; --line:#2a384b;
 --ink:#f0f5fc; --muted:#a1b1c7; --accent:#80baff; --tint:#1b3553;
 --active:#5be3be; --active-bg:#10352f; --dots:#263447;
 background:var(--page); color:var(--ink); font:15px/1.45 "Segoe UI",system-ui,sans-serif;
}
:root[data-theme=light] {
 color-scheme:light;
 --page:#eef3f8; --surface:#fff; --field:#f5f8fc; --line:#cfdae8;
 --ink:#162339; --muted:#50647c; --accent:#1258aa; --tint:#deedff;
 --active:#09674f; --active-bg:#d9f6ec; --dots:#d6e0eb;
}
body {max-width:1280px;padding:0 clamp(12px,3vw,40px) 28px}
.dashboard,.identity,.actions,.run-info,.actions button,.connection-option,.connection-toolbar {
 display:flex;align-items:center;gap:10px
}
.dashboard {padding:14px 0;justify-content:space-between;flex-wrap:wrap;border-bottom:1px solid var(--line)}
.identity {min-width:0}
.identity h1 {font-size:clamp(17px,2vw,22px);letter-spacing:-.6px;margin:0;font-weight:650}
.identity h1 span {color:var(--muted);font-weight:400}
.identity svg {width:30px;height:30px;padding:6px;border-radius:12px;background:var(--tint);color:var(--accent)}
.actions {gap:7px;flex-wrap:wrap}
.actions button,.connection-option,.task-controls button,.task-controls select,.visual-switch {
 color:var(--ink);background:var(--surface);border:1px solid var(--line);border-radius:9px;font-size:13px;font-weight:550
}
.actions button {height:38px;justify-content:center;padding:0 10px}
.actions svg,.connection-option svg {width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;flex:none}
.actions button:hover,.connection-option:hover,.task-controls button:hover {background:var(--tint);border-color:var(--accent)}
button:focus-visible,summary:focus-visible,select:focus-visible,input:focus-visible {outline:2px solid var(--accent);outline-offset:3px}
.run-info {padding:12px 0;flex-wrap:wrap;font-size:14px}
#program-banner {display:flex;align-items:center;gap:7px;color:var(--muted);margin:0;font-size:13px}
#program-banner::before {content:"";width:8px;height:8px;border-radius:50%;background:currentColor}
#program-banner.running {color:var(--active)}
#program-banner.running::before {box-shadow:0 0 9px var(--active)}
#project-name {overflow-wrap:anywhere;font-weight:600}
#twin-status:empty {display:none}
.connection-toolbar {border:0;background:none;padding:0;margin:0 0 20px;gap:14px}
.connection-source {color:var(--muted);font-size:13px}
.connection-options {gap:8px}
.connection-option {padding:9px 13px;gap:9px}
.connection-state {color:var(--muted);font-size:12px}
.connection-option[aria-pressed=true] {background:var(--active-bg);border-color:var(--active);color:var(--active)}
.connection-option[aria-pressed=true] .connection-state {color:inherit}
.connection-option[aria-pressed=true] .connection-state:before {background:currentColor}
.card,.task-schedule,#oled-zoom {
 background:var(--surface);color:var(--ink);border:1px solid var(--line);border-radius:16px;box-shadow:0 6px 24px #0001
}
.card {padding:clamp(14px,1.8vw,22px)}
.unit-card h2,.coupled-card>h2 {font-size:18px;font-weight:620;letter-spacing:-.25px;margin-bottom:14px}
.module-badge {background:var(--tint);color:var(--accent);font:600 14px monospace}
.tabs,.unit-card>.tabs {gap:16px;border-color:var(--line);margin:0 0 16px}
.tabs button,.unit-card>.tabs button {padding:7px 4px 11px;font-size:14px;color:var(--muted);border-width:2px}
.tabs button:hover,.tabs button[aria-selected=true],.unit-card>.tabs button[aria-selected=true] {background:none;color:var(--accent);border-bottom-color:currentColor}
.assembly-stage,.unit-stage {
 background:radial-gradient(var(--dots) 1px,transparent 1.15px) center/18px 18px,var(--field);
 border-radius:12px;box-shadow:inset 0 0 0 1px var(--line)
}
.assembly-stage {padding-block:58px 44px}
.visual-switch {top:-44px;box-shadow:0 2px 6px #0002}
.visual-switch button,.assembly-rig .visual-switch button {color:var(--muted);padding:5px 11px;font-size:12px;font-weight:550}
.visual-switch button[aria-pressed=true] {color:var(--accent);background:var(--tint)}
.assembly-rig .visual-switch {top:-43px}
.unit-stage .visual-switch {top:-36px}
@container module-layout (max-width:710px) {
 .assembly-rig,.assembly-rig.slb-coupling,.assembly-rig.keypad-coupling {gap:96px}
 .assembly-stage {padding-block:36px 32px}
}
.module-link-status,.module-help,small,.task-schedule p,.slb-labels {color:var(--muted)}
.status,.module-settings summary,.assembly-settings>section>h3 {color:var(--accent)}
.module-settings details {border-color:var(--line)}
.module-settings input:not([type=checkbox]),.port {color:var(--ink);background:var(--field);border:1px solid var(--line);border-radius:8px;padding:8px;box-sizing:border-box;max-width:100%}
.module-settings label,.module-settings .buttons>* {min-width:0;max-width:100%}
.module-settings,.assembly-settings {overflow-wrap:anywhere}
.module-settings button,#oled-zoom button {background:#2563c2;color:white;font-size:14px}
.module-settings button:hover,#oled-zoom button:hover {background:#164f9f}
.task-schedule {padding:14px 18px}
#task-states {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,205px),1fr));gap:8px;margin-top:12px}
.thread-state {display:grid;align-content:start;min-height:6em;gap:4px;padding:10px 12px;border:1px solid var(--line);border-left:4px solid var(--signal);border-radius:8px;background:var(--field);font-size:13px;overflow-wrap:anywhere;--signal:#8591a4}
.thread-state[data-state=active] {--signal:#19b68d}
.thread-state[data-state=ready] {--signal:#589de9}
.thread-state[data-state=blocked] {--signal:#dd9a33}
.thread-state[data-state=paused] {--signal:#aa87e6}
.thread-state[data-state=deadlock],#task-deadlock {--signal:#ed606a;border-left:4px solid var(--signal);background:color-mix(in srgb,var(--signal) 10%,var(--field))}
.thread-state span {color:var(--muted)}
.thread-state strong {color:var(--accent)}
#task-deadlock {padding:10px;border-radius:6px;color:var(--ink)}
.task-controls button[aria-pressed=true] {color:var(--accent);border-color:currentColor}
.task-grid {background:#111c29;border-radius:9px;padding:12px;color:#e8edf2}
@media(min-width:781px) {
 .coupled-card {display:grid;grid-template-columns:1fr auto;align-items:center;column-gap:20px}
 .coupled-card>.tabs {margin:0;border-bottom:0}
 .coupled-card>h2 {margin:0}
 .coupled-card>[role=tabpanel] {grid-column:1/-1;min-width:0;margin-top:12px}
}
.module-help strong {color:var(--ink)}
.module-settings .status {overflow-wrap:anywhere}
#oled-zoom-text {overflow:auto}
.unit-stage .module-visual {margin-top:42px}
#module-1 .unit-stage,#module-2 .unit-stage {justify-content:center}
#module-2 .unit-stage,#module-3 .unit-stage {padding-inline:18px}
/* Device finishes and panel lettering */
.main-unit {
 background:linear-gradient(115deg,#7793ae55,transparent 50%),repeating-linear-gradient(0deg,#ffffff06 0 1px,transparent 1px 3px),linear-gradient(135deg,#405f7f,#233d5b);
 border-radius:5%;box-shadow:inset 0 2px 2px #ffffff57,inset 0 0 0 1px #8ca7c4,0 8px #1a2e45,0 18px 22px #0005
}

.main-unit .unit-oled {
 background:repeating-linear-gradient(0deg,#030d17 0 2px,#081523 2px 3px);
 color:#b0f2ff;text-shadow:0 0 3px #36c7ff77;border-radius:3px;border-color:#020810;
 box-shadow:0 0 0 4px #172638,0 2px 0 4px #829ab4,inset 0 0 8px #000
}
.main-unit .main-chord {background:#192d43;color:#f1f7ff;border:1px solid #7990a9;box-shadow:0 2px 0 #101e2d;display:grid;place-items:center;padding:1.5cqw 0;border-radius:2cqw}
.main-chord svg {width:58%;color:#ffb36b;pointer-events:none}
.main-chord[aria-pressed=true] svg {color:white}
.main-unit .main-chord[aria-pressed=true] {background:#c05609;box-shadow:inset 0 2px 4px #0005}
.module {border-radius:3%;background:linear-gradient(135deg,#fffdf5,#ded8ca);box-shadow:inset 0 2px 2px white,inset 0 0 0 1px #beb8ab,0 8px #908676,0 18px 22px #0005;container-type:inline-size}

.screw {box-shadow:0 0 0 1px #0005,0 1px 2px #fff9,inset 0 0 2px #0008}
.module-key {box-shadow:0 0 0 2px #402710,0 0 0 3px #b29d85,0 4px 5px #0007,inset 1px 2px 3px #ffdb9d}
.board-lamp,.unit-rgb {box-sizing:border-box;box-shadow:inset 1px 2px 4px #000b,0 1px 2px #fff9}
.board-lamp.on {box-shadow:inset 1px 2px 4px #fffa,0 0 9px var(--lit),0 0 20px color-mix(in srgb,var(--lit) 45%,transparent)}
.keypad-board {background:linear-gradient(135deg,#4c6279,#27384d)}
.keypad-key {background:linear-gradient(#2c4056,#1a293c);border-color:#6e829b}
@media(prefers-reduced-motion:no-preference) {
 .module-key,.main-chord,.keypad-key {transition:filter .1s,box-shadow .1s,translate .1s}
 .module-key[aria-pressed=true],.main-chord[aria-pressed=true] {translate:0 2px}
}
@media(max-width:780px) {
 body {padding-inline:12px}
 .dashboard {padding:14px 0}
 .connection-toolbar {gap:8px}
 .connection-options {width:100%}
 .connection-option {flex:auto;justify-content:space-between}
 .connection-option .connection-state {margin-left:auto}
 .unit-stage {padding-block:20px}
 .actions button {height:34px}
}
@media(max-width:520px) {
 .connection-option {width:100%}
 .run-info {gap:5px 12px}
 .unit-card h2,.coupled-card>h2 {font-size:16px}
 .visual-switch button,.assembly-rig .visual-switch button {padding:5px 8px}
}
/* Compact controls for split editor groups and shallow panels. */
@media(max-width:780px),(max-height:680px) {
 .dashboard {padding:8px 0;gap:6px}
 .run-info {padding:8px 0}
 .connection-toolbar {margin-bottom:10px}
 .connection-source {display:none}
 .connection-option {padding:6px 9px}
 .coupled-card {padding:12px}
 .coupled-card>h2,.coupled-card>.tabs {margin-bottom:6px}
 .coupled-card>.tabs button {padding-block:5px}
}
@media(max-width:580px) {
 .identity h1 span,.actions #twin-restart span {display:none}
 .identity svg {width:22px;height:22px;padding:4px}
 .actions {gap:4px}
 .actions button {padding-inline:7px}
 .connection-options {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px}
 .connection-option {display:grid;justify-items:center;justify-content:center;gap:2px;white-space:normal;padding:6px 1px;font-size:clamp(10px,2.7vw,13px)}
 .connection-option .connection-state {margin:0;font-size:10px}
 .connection-option svg {display:none}
 .assembly-stage {padding-block:28px 22px}
}
@media(max-width:360px) {
 .connection-options {grid-template-columns:1fr}
 .connection-option {display:flex;justify-content:space-between;padding:4px 8px;font-size:12px}
}
@media(min-width:781px) and (max-height:680px) {
 .connection-layout>* {--main-unit-size:min(340px,calc((100cqw - 66px)/2.775455),max(205px,calc(100dvh - 315px)))}
 .assembly-stage {padding-block:46px 24px}
}
</style></head><body>
<header class="dashboard">
<div class="identity"><svg aria-hidden="true" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
  <g fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <rect x="2.5" y="4" width="17" height="17" rx="2"/>
    <path d="M7 2v2m7-2v2m5.5 5H22m-2.5 3H22m-2.5 3H22"/>
    <rect x="5.5" y="8" width="8" height="5" rx=".6"/>
  </g>
  <g fill="currentColor">
    <circle cx="16.5" cy="9" r=".8"/>
    <circle cx="16.5" cy="12" r=".8"/>
    <circle cx="6.5" cy="17" r="1.2"/>
    <circle cx="15.5" cy="17" r="1.2"/>
  </g>
</svg>
<h1>MiniCtrlBox <span>Digital Twin</span></h1></div>
<div class="actions">
<button id="twin-restart" aria-label="Twin neu starten" onclick="restartTwin()" title="Twin und zuletzt geladenes Programm neu starten. EEPROM bleibt erhalten."><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 11a9 9 0 1 1 2 7M3 4v7h7"/></svg><span>Twin neu starten</span></button>
<button id="theme" aria-label="Helles Design" aria-pressed="false" title="Helles Design"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0"/></svg></button>
<button id="fullscreen" aria-label="Vollbild" aria-pressed="false" title="Vollbild"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6"/></svg></button>
</div></header>
<div class="run-info"><strong id="project-name"></strong><p id="program-banner" class="program-banner" role="status">Verbindung wird aufgebaut …</p></div>
<p id="twin-status" class="status" role="status" aria-live="polite"></p>
<details id="task-schedule" class="task-schedule" hidden>
<summary>Thread-Prioritäten</summary>
<div class="task-controls">
<label>Zeitfenster <select id="task-window">
<option value="2000000">2 s</option><option value="500000">500 ms</option><option value="100000">100 ms</option>
</select></label>
<button id="task-freeze" type="button" aria-pressed="false">Ansicht anhalten</button>
</div>
<p class="task-legend"><span style="--swatch:#8ccbc4">Task läuft</span><span style="--swatch:#64778d">Leerlauf</span><span style="--swatch:#ffd376">Unterbrechung</span><span style="--swatch:repeating-linear-gradient(135deg,#51677b 0 2px,#1c2b39 2px 4px)">Keine Aufzeichnung</span></p>
<div class="task-grid" tabindex="0" role="region" aria-label="Task-Zeitraster">
<div class="task-chart" id="task-trace"></div>
</div>
<p id="task-interruption" hidden></p>
<p id="task-memory"></p>
<p id="task-deadlock" role="alert" hidden></p>
<div id="task-states" aria-label="Task-Zustände und Abhängigkeiten"></div>
</details>
<div class="connection-toolbar" role="group" aria-label="Erweiterung mit MiniCtrlBox verbinden">
<span class="connection-source">Erweiterungen</span>
<div class="connection-options">
<button id="connection-toggle" class="connection-option" aria-pressed="false" onclick="toggleConnection()"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M8 2h8v20H8zM11 6h2m-2 6h2m-2 6h2"/></svg><span>Kreuzungsmodul</span><span id="connection-status" class="connection-state">Getrennt</span></button>
<button id="slb-connection-toggle" class="connection-option" aria-pressed="false" onclick="toggleSLBConnection()"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 7h3m5 0h10M3 17h10m5 0h3M6 4h5v6H6zM13 14h5v6h-5z"/></svg><span>SwitchLEDBoard</span><span id="slb-connection-status" class="connection-state">Getrennt</span></button>
<button id="keypad-connection-toggle" class="connection-option" aria-pressed="false" onclick="toggleKeyPadConnection()"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M3 3h18v18H3zM8 8h.1m4 0h.1m4 0h.1M8 12h.1m4 0h.1m4 0h.1M8 16h.1m4 0h.1m4 0h.1"/></svg><span>Tastaturmodul</span><span id="keypad-connection-status" class="connection-state">Getrennt</span></button>
</div></div>
<div id="connection-layout" class="connection-layout" role="group" aria-label="MiniCtrlBox und Erweiterungen">

<article id="coupled-card" class="card coupled-card" hidden>
<h2 id="coupled-title">MiniCtrlBox + Erweiterung</h2>
<nav class="tabs" role="tablist" aria-labelledby="coupled-title">
<button id="tab-coupled-view" role="tab" aria-selected="true" aria-controls="panel-coupled-view" tabindex="0">Ansicht</button>
<button id="tab-coupled-settings" role="tab" aria-selected="false" aria-controls="panel-coupled-settings" tabindex="-1">Einstellungen</button>
</nav>
<div id="panel-coupled-view" role="tabpanel" aria-labelledby="tab-coupled-view">
<div class="assembly-stage"><div id="assembly-rig" class="assembly-rig" role="group" aria-label="MiniCtrlBox mit Kreuzungsmodul verbunden"></div>
<svg id="module-cable" class="module-cable" aria-hidden="true" focusable="false" hidden><path class="cable-edge"/><path class="cable-body"/><path class="cable-stripe"/><rect class="cable-plug"/><rect class="cable-plug"/></svg></div>
</div>
<div id="panel-coupled-settings" class="assembly-settings" role="tabpanel" aria-labelledby="tab-coupled-settings" hidden>
<section id="assembly-settings-1"><h3>MiniCtrlBox</h3></section><section id="assembly-settings-2"><h3 id="assembly-partner-title">Erweiterung</h3></section>
</div></article>
<div id="separate-modules" class="modules-grid">
<article id="module-1" class="card unit-card"><h2 id="module-1-title"><span class="module-badge">1</span> MiniCtrlBox</h2><p class="module-link-status">Erweiterungsanschluss rechts</p><nav class="tabs" role="tablist" aria-labelledby="module-1-title">
<button id="tab-1-view" role="tab" aria-selected="true" aria-controls="panel-1-view" tabindex="0">Ansicht</button>
<button id="tab-1-settings" role="tab" aria-selected="false" aria-controls="panel-1-settings" tabindex="-1">Einstellungen</button>
</nav>
<div id="panel-1-view" class="tab-panel" role="tabpanel" aria-labelledby="tab-1-view"><div class="unit-stage"><div class="main-unit" role="group" aria-label="MiniCtrlBox nach Hardwarevorlage">
<span class="can-socket first" title="CAN-Anschluss"></span><span class="can-socket second" title="CAN-Anschluss"></span><span id="module-1-socket" class="expansion-socket" title="Erweiterungsanschluss rechts"></span>
<span class="screw tl"></span><span class="screw tr"></span><span class="screw bl"></span><span class="screw br"></span>
<div id="oled" class="oled unit-oled" role="button" tabindex="0" aria-label="OLED-Display vergrößern" aria-haspopup="dialog" onclick="openOLED()"></div>
<div class="unit-rgb" id="unit-rgb-0" style="top:40%" role="img" aria-label="RGB-LED 0"></div>
<div class="unit-rgb" id="unit-rgb-1" style="top:54%" role="img" aria-label="RGB-LED 1"></div>
<button id="main-key-left" class="module-key key-left" aria-label="Linker Taster 2" aria-pressed="false" title="Linker Taster 2"></button>
<button id="main-key-right" class="module-key key-right" aria-label="Rechter Taster 1" aria-pressed="false" title="Rechter Taster 1"></button>
<button id="main-key-both" class="main-chord" aria-label="Beide MiniCtrlBox-Taster gleichzeitig drücken" aria-pressed="false" title="Gedrückt halten: beide Taster gleichzeitig. Loslassen: beide freigeben.">
 <svg viewBox="0 0 42 18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8">
  <circle cx="9" cy="9" r="6"/><path d="M15 9h12"/><circle cx="33" cy="9" r="6"/>
 </svg>
</button>
</div></div></div>
<div id="panel-1-settings" class="tab-panel module-settings" role="tabpanel" aria-labelledby="tab-1-settings" hidden><div class="main-controls"><h3>Anwenderprogramm</h3>
<label>Projektordner <input id="program-path" type="text" aria-label="Projektordner des C++-Programms"></label>
<div class="buttons"><button id="program-start" onclick="startProgram()">Programm starten</button><button id="program-stop" onclick="act('program_stop')">Programm stoppen</button></div>
<div id="program-status" class="status" role="status"></div>
</div><details><summary>EEPROM und CAN-Bus</summary><div class="extra-settings"><h3>EEPROM</h3>
<div class="buttons"><input id="project" type="text" placeholder="Projektname"><button onclick="textAct('eeprom','project')">EEPROM speichern</button></div><div id="projectState" class="status"></div>
<div id="eepromBytes" class="status"></div>
<h3>CAN-Bus</h3><div class="buttons"><label>CAN-ID <input id="canId" value="0x1A" aria-label="CAN-Identifier"></label><input id="canText" maxlength="8" value="Hallo"><button onclick="textAct('can','canText')">Senden</button></div><div id="canState" class="status"></div><p>Bei laufendem Programm wird an dessen CAN-Eingang gesendet. Empfang zeigt die Antwort des Programms.</p></div></details>
<details><summary>Weitere Simulatorfunktionen</summary><div class="extra-settings"><h3>Servo, Sensoren und Aktoren</h3>
<label>Servo: <input id="servo" type="range" min="0" max="180" value="90" oninput="act('servo',{angle:+this.value})"> <span id="servoState"></span></label>
<label>Temperatur °C <input id="temp" type="number" value="20" step="0.1"></label>
<label>Feuchte % <input id="hum" type="number" value="50" step="0.1"></label>
<label>CO₂ ppm <input id="co2" type="number" value="400"></label><button onclick="sensors()">Sensorwerte übernehmen</button><div id="sensorState" class="status"></div>
<div class="buttons"><label><input id="relais" type="checkbox" onchange="actor('relais',this.checked)"> Relais</label><label><input id="buzzer" type="checkbox" onchange="actor('buzzer',this.checked)"> Buzzer</label><label><input id="actorLed" type="checkbox" onchange="actor('led',this.checked)"> LED</label></div></div></details></div></article>
<article id="module-2" class="card unit-card"><h2 id="module-2-title"><span class="module-badge">2</span> Kreuzungsmodul</h2><p id="module-2-status" class="module-link-status">Nicht verbunden · inaktiv</p><nav class="tabs" role="tablist" aria-labelledby="module-2-title">
<button id="tab-2-view" role="tab" aria-selected="true" aria-controls="panel-2-view" tabindex="0">Ansicht</button>
<button id="tab-2-settings" role="tab" aria-selected="false" aria-controls="panel-2-settings" tabindex="-1">Einstellungen</button>
</nav>
<div id="panel-2-view" class="tab-panel" role="tabpanel" aria-labelledby="tab-2-view"><div class="unit-stage"><div id="module-2-visual" class="module-visual"><div class="visual-switch" role="group" aria-label="Ansicht von Kreuzungsmodul">
<button id="visual-hardware" aria-pressed="true" onclick="chooseVisual('hardware')">Platine</button>
<button id="visual-traffic" aria-pressed="false" onclick="chooseVisual('traffic')">Ampeln</button>
</div><span id="module-2-socket" class="module-input" title="Erweiterungsanschluss zu MiniCtrlBox"></span><div class="module" role="group" aria-label="Kreuzungsmodul nach Hardwarevorlage">
<span class="screw tl"></span><span class="screw tr"></span><span class="screw bl"></span><span class="screw br"></span>
<div id="lamp-h-0" class="board-lamp red" style="left:30%;top:35%" role="img" aria-label="Fahrzeugampel waagerecht: Rot"></div>
<div id="lamp-h-1" class="board-lamp yellow" style="left:36.5%;top:35%" role="img" aria-label="Fahrzeugampel waagerecht: Gelb"></div>
<div id="lamp-h-2" class="board-lamp green" style="left:43%;top:35%" role="img" aria-label="Fahrzeugampel waagerecht: Grün"></div>
<div id="lamp-v-0" class="board-lamp red" style="left:30%;top:52%" role="img" aria-label="Fahrzeugampel senkrecht: Rot"></div>
<div id="lamp-v-1" class="board-lamp yellow" style="left:30%;top:62%" role="img" aria-label="Fahrzeugampel senkrecht: Gelb"></div>
<div id="lamp-v-2" class="board-lamp green" style="left:30%;top:72%" role="img" aria-label="Fahrzeugampel senkrecht: Grün"></div>
<div id="board-extras"></div><div id="board-keys"></div>
</div><div id="panel-2-traffic" class="inline-traffic" role="region" aria-label="Ampelansicht" hidden>
<div class="street-scene" id="street-scene" role="group" aria-label="Straßenkreuzung mit zwei Fahrzeugampeln und zwei Fußgängerampeln">
<div class="road horizontal"></div><div class="road vertical"></div><div class="lane horizontal"></div><div class="lane vertical"></div><div class="junction"></div>
<div class="crosswalk south"></div><div class="crosswalk west"></div>
<div class="stop-line west"></div><div class="stop-line south"></div>
<svg class="direction-arrow east" viewBox="0 0 40 12" role="img" aria-label="Fahrtrichtung nach rechts"><path d="M3 6H36M30 1L36 6L30 11"/></svg>
<svg class="direction-arrow north" viewBox="0 0 12 40" role="img" aria-label="Fahrtrichtung nach oben"><path d="M6 37V4M1 10L6 4L11 10"/></svg>
<div id="street-signals"></div></div>
</div>
</div></div></div>
<div id="panel-2-settings" class="tab-panel module-settings" role="tabpanel" aria-labelledby="tab-2-settings" hidden><div class="module-controls"><h3>Programmsteuerung</h3>
<p class="module-help">Die Ampeln zeigen nur die Ausgaben des laufenden Anwenderprogramms. Ohne Programm bleiben alle Lichter aus.</p>
<div id="phase" class="phase"></div><div id="interrupt" class="status" role="status"></div>
</div></div></article>
<article id="module-3" class="card unit-card"><h2 id="module-3-title"><span class="module-badge">3</span> SwitchLEDBoard</h2><p id="module-3-status" class="module-link-status">Nicht verbunden · inaktiv</p><nav class="tabs" role="tablist" aria-labelledby="module-3-title">
<button id="tab-3-view" role="tab" aria-selected="true" aria-controls="panel-3-view" tabindex="0">Ansicht</button>
<button id="tab-3-settings" role="tab" aria-selected="false" aria-controls="panel-3-settings" tabindex="-1">Einstellungen</button>
</nav>
<div id="panel-3-view" class="tab-panel" role="tabpanel" aria-labelledby="tab-3-view"><div class="unit-stage"><div id="module-3-visual" class="slb-visual"><span id="module-3-socket" class="module-input" title="Erweiterungsanschluss zu MiniCtrlBox"></span><div class="slb-board" role="group" aria-label="SwitchLEDBoard mit acht LEDs und acht Kippschaltern"><span class="screw tl"></span><span class="screw tr"></span><span class="screw bl"></span><span class="screw br"></span><div id="slb-leds" class="slb-column"></div><div id="slb-switches" class="slb-column"></div></div><div class="slb-labels"><span>LED 7–0</span><span>Kippschalter S7–S0</span></div></div></div></div>
<div id="panel-3-settings" class="tab-panel module-settings" role="tabpanel" aria-labelledby="tab-3-settings" hidden><div id="slb-interrupt" class="status" role="status"></div><p class="module-help">Die LEDs werden ausschließlich über <code>CPortExpRem</code> vom laufenden Anwenderprogramm gesteuert.</p></div></article>
<article id="module-4" class="card unit-card"><h2 id="module-4-title"><span class="module-badge">4</span> Tastaturmodul</h2><p id="module-4-status" class="module-link-status">Nicht verbunden · inaktiv</p>
<nav class="tabs" role="tablist" aria-labelledby="module-4-title">
<button id="tab-4-view" role="tab" aria-selected="true" aria-controls="panel-4-view" tabindex="0">Ansicht</button>
<button id="tab-4-settings" role="tab" aria-selected="false" aria-controls="panel-4-settings" tabindex="-1">Einstellungen</button></nav>
<div id="panel-4-view" class="tab-panel" role="tabpanel" aria-labelledby="tab-4-view"><div class="unit-stage keypad-stage"><div id="module-4-visual" class="keypad-visual"><span id="module-4-socket" class="module-input" title="Erweiterungsanschluss zur MiniCtrlBox"></span><div class="keypad-board" role="group" aria-label="Tastaturmodul mit 16 Tasten"><div class="keypad-indicators"><div id="keypad-led-0" class="keypad-indicator red" role="img" aria-label="Rote Keypad-LED"></div><div id="keypad-led-1" class="keypad-indicator green" role="img" aria-label="Grüne Keypad-LED"></div></div><div id="keypad-grid" class="keypad-grid"></div><div id="keypad-beeper" class="keypad-beeper">Beeper</div></div></div></div></div>
<div id="panel-4-settings" class="tab-panel module-settings" role="tabpanel" aria-labelledby="tab-4-settings" hidden><p class="module-help">Tasten, LEDs und Beeper werden über <code>CKeyPad</code> nach MiniCtrlBoxLib 6.12 simuliert. Der Erweiterungsanschluss liegt links und koppelt direkt an die rechte Seite der MiniCtrlBox.</p></div></article>
</div>
</div>
<dialog id="oled-zoom" aria-labelledby="oled-zoom-title"><div class="oled-zoom-header"><h2 id="oled-zoom-title">OLED-Display</h2><button onclick="document.getElementById('oled-zoom').close()">Schließen</button></div><pre id="oled-zoom-text" aria-label="OLED-Inhalt"></pre></dialog>
<script>
const $=id=>document.getElementById(id);let state={},actionQueue=Promise.resolve(),twinRestarting=false;
function applyTheme(light){
 document.documentElement.dataset.theme=light?'light':'dark';
 $('theme').setAttribute('aria-pressed',String(light));
 $('theme').title=light?'Dunkles Design':'Helles Design';
}
try { applyTheme(localStorage.getItem('mcb-theme')==='light') } catch { applyTheme(false) }
$('theme').addEventListener('click',()=>{
 applyTheme(document.documentElement.dataset.theme!=='light');
 try { localStorage.setItem('mcb-theme',document.documentElement.dataset.theme) } catch {}
});
$('fullscreen').hidden=!document.fullscreenEnabled;
$('fullscreen').addEventListener('click',async()=>{
 try {
  if(document.fullscreenElement)await document.exitFullscreen();
  else await document.documentElement.requestFullscreen();
 } catch { $('twin-status').textContent='Vollbild ist in diesem Fenster nicht verfügbar.' }
});
document.addEventListener('fullscreenchange',()=>{
 $('fullscreen').setAttribute('aria-pressed',String(!!document.fullscreenElement));
 $('fullscreen').title=document.fullscreenElement?'Vollbild beenden':'Vollbild';
});
async function api(path,body){let o={};if(body)o={method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};let r=await fetch(path,o);if(!r.ok)throw Error(await r.text());return r.json()}
function act(action,extra={}){actionQueue=actionQueue.catch(()=>{}).then(async()=>{state=await api('/api/action',{action,...extra});render()});return actionQueue}
function textAct(action,id){act(action,{text:$(id).value,...(action==='can'?{identifier:$('canId').value}:{})})}function actor(name,v){act('actor',{name,state:v})}
function sensors(){act('sensors',{temperature:+$('temp').value,humidity:+$('hum').value,co2:+$('co2').value})}
async function restartTwin(){
 if(twinRestarting)return;
 twinRestarting=true;$('twin-restart').disabled=true;$('twin-status').textContent='Twin wird neu gestartet …';
 for(const i of [...heldKeys])setKey(i,false);for(const i of [...heldKeyPadKeys])setKeyPadKey(i,false);releaseMainKeys();
 try{await act('twin_restart');$('twin-status').textContent='Twin neu gestartet. EEPROM bleibt erhalten.'}
 catch(error){$('twin-status').textContent=error.message}
 finally{twinRestarting=false;$('twin-restart').disabled=!!state.program_debug}
}
async function startProgram(){
 $('program-start').disabled=true;$('program-status').textContent='C++-Programm wird gebaut …';
 try{await act('program_start',{path:$('program-path').value})}catch(error){$('program-status').textContent=error.message}finally{$('program-start').disabled=false}
}
function chooseVisual(mode){
 document.querySelector('#module-2-visual > .module').hidden=mode==='traffic';$('panel-2-traffic').hidden=mode!=='traffic';
 $('visual-hardware').setAttribute('aria-pressed',String(mode!=='traffic'));$('visual-traffic').setAttribute('aria-pressed',String(mode==='traffic'));
}
function openOLED(){$('oled-zoom-text').textContent=(state.oled||[]).join('\n');if(!$('oled-zoom').open)$('oled-zoom').showModal()}
$('oled').addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();openOLED()}});
function toggleConnection(){for(const i of [...heldKeys])setKey(i,false);for(const i of [...heldKeyPadKeys])setKeyPadKey(i,false);return act('module_connection',{state:!state.module_connected})}
function toggleSLBConnection(){for(const i of [...heldKeys])setKey(i,false);for(const i of [...heldKeyPadKeys])setKeyPadKey(i,false);return act('slb_connection',{state:!state.slb_connected})}
function toggleKeyPadConnection(){for(const i of [...heldKeys])setKey(i,false);for(const i of [...heldKeyPadKeys])setKeyPadKey(i,false);return act('keypad_connection',{state:!state.keypad_connected})}
const mainHardware=document.querySelector('.main-unit'),mainHardwareHome=mainHardware.parentElement;
const mainSettings=$('panel-1-settings'),mainSettingsHome=mainSettings.parentElement;
const couplingPartners={
 module2:{view:$('module-2-visual'),settings:$('panel-2-settings'),settingsTab:'tab-2-settings',title:'MiniCtrlBox + Kreuzungsmodul',partnerTitle:'Kreuzungsmodul'},
 module3:{view:$('module-3-visual'),settings:$('panel-3-settings'),settingsTab:'tab-3-settings',title:'MiniCtrlBox + SwitchLEDBoard',partnerTitle:'SwitchLEDBoard'},
 module4:{view:$('module-4-visual'),settings:$('panel-4-settings'),settingsTab:'tab-4-settings',title:'MiniCtrlBox + Tastaturmodul',partnerTitle:'Tastaturmodul'}
};
for(const partner of Object.values(couplingPartners)){partner.viewHome=partner.view.parentElement;partner.settingsHome=partner.settings.parentElement}
let couplingLayout=null;
function restorePanel(panel,home,tab){home.appendChild(panel);panel.hidden=$(tab).getAttribute('aria-selected')!=='true'}
function syncCoupling(kind){
 if(couplingLayout===kind)return;
 if(couplingLayout){const previous=couplingPartners[couplingLayout];mainHardwareHome.appendChild(mainHardware);restorePanel(mainSettings,mainSettingsHome,'tab-1-settings');previous.viewHome.appendChild(previous.view);restorePanel(previous.settings,previous.settingsHome,previous.settingsTab)}
 couplingLayout=kind;
 if(kind){const partner=couplingPartners[kind];$('assembly-rig').append(mainHardware,partner.view);$('assembly-settings-1').appendChild(mainSettings);$('assembly-settings-2').appendChild(partner.settings);mainSettings.hidden=false;partner.settings.hidden=false;$('coupled-title').textContent=partner.title;$('assembly-partner-title').textContent=partner.partnerTitle;$('assembly-rig').classList.toggle('slb-coupling',kind==='module3');$('assembly-rig').classList.toggle('keypad-coupling',kind==='module4');$('assembly-rig').setAttribute('aria-label',partner.title);selectTab($('tab-coupled-view'))}
 $('coupled-card').hidden=!kind;$('separate-modules').hidden=!!kind;scheduleCable();
}
let cableFrame=0;
function scheduleCable(){if(!cableFrame)cableFrame=requestAnimationFrame(()=>{cableFrame=0;drawModuleCable()})}
function drawModuleCable(){
 const svg=$('module-cable'),rig=$('assembly-rig'),stage=rig.parentElement;
 const socket=mainHardware.querySelector('.expansion-socket'),input=couplingLayout&&couplingPartners[couplingLayout].view.querySelector('.module-input');
 if(!input||!socket||!stage.getClientRects().length){svg.setAttribute('hidden','');return}
 const bounds=stage.getBoundingClientRect(),a=socket.getBoundingClientRect(),b=input.getBoundingClientRect();
 if(!a.width||!b.width){svg.setAttribute('hidden','');return}
 const sx=(a.left+a.right)/2-bounds.left,sy=(a.top+a.bottom)/2-bounds.top,tx=(b.left+b.right)/2-bounds.left,ty=(b.top+b.bottom)/2-bounds.top;
 const stacked=getComputedStyle(rig).gridTemplateColumns.trim().split(/\s+/).length===1;
 let d;
 if(stacked){
  const main=mainHardware.getBoundingClientRect(),partner=couplingPartners[couplingLayout].view.getBoundingClientRect();
  const mid=main.bottom-bounds.top+32;
  const right=Math.min(bounds.width-9,sx+32),left=Math.max(9,tx-32);
  const r=Math.max(1,Math.min(12,(right-sx)/2,(tx-left)/2,(mid-sy)/2,(ty-mid)/2));
  d=`M ${sx} ${sy} H ${right-r} Q ${right} ${sy} ${right} ${sy+r} V ${mid-r} Q ${right} ${mid} ${right-r} ${mid} H ${left+r} Q ${left} ${mid} ${left} ${mid+r} V ${ty-r} Q ${left} ${ty} ${left+r} ${ty} H ${tx}`;
 }else{
  const bend=Math.max(16,Math.abs(tx-sx)*.5);d=`M ${sx} ${sy} C ${sx+bend} ${sy} ${tx-bend} ${ty} ${tx} ${ty}`;
 }
 svg.setAttribute('viewBox',`0 0 ${bounds.width} ${bounds.height}`);for(const path of svg.querySelectorAll('path'))path.setAttribute('d',d);
 const plugs=svg.querySelectorAll('rect');
 for(const [i,port] of [a,b].entries()){
  plugs[i].setAttribute('x',port.left-bounds.left-2);plugs[i].setAttribute('y',port.top-bounds.top-2);
  plugs[i].setAttribute('width',port.width+4);plugs[i].setAttribute('height',port.height+4);
 }
 svg.removeAttribute('hidden');
}
const cableObserver=new ResizeObserver(scheduleCable);
cableObserver.observe($('assembly-rig').parentElement);
cableObserver.observe($('assembly-rig'));
window.addEventListener('resize',scheduleCable);

const extraLamps=[
 {color:'red',x:30,y:23,kind:'small'}, {color:'green',x:35.5,y:23,kind:'small'},
 {color:'red',x:37,y:52,kind:'small'}, {color:'green',x:37,y:61,kind:'small'},
 {color:'orange',x:72,y:22,kind:'indicator'}, {color:'orange',x:72,y:42,kind:'indicator'},
 {color:'blue',x:72,y:62,kind:'indicator'}, {color:'blue',x:72,y:82,kind:'indicator'}
];
const streetSignals=[{channel:'ew',x:25,y:34},{channel:'ns',x:64,y:43}];
const pedestrianSignals=[{leds:[0,1]},{leds:[2,3]}];
const pedestrianIcons=[`<circle cx="12" cy="4" r="2" stroke="none"/><path d="M9 9V14M15 9V14M12 8V15M10 9H14M12 15L9 21M12 15L15 21" fill="none"/>`,`<circle cx="14" cy="4" r="2" stroke="none"/><path d="M12 8L10 14L6 19M12 8L17 12L20 10M12 8L8 9L5 13M10 14L15 16L16 21" fill="none"/>`];
$('street-signals').innerHTML=streetSignals.map((signal,n)=>`<div class="traffic-pair" style="left:${signal.x}%;top:${signal.y}%" role="group" aria-label="Fahrzeug- und Fußgängerampel an einem gemeinsamen Mast"><div class="street-signal vehicle" data-pair="${n}" tabindex="0" title="Fahrzeugampel mit zugehöriger Fußgängerampel"><div class="signal-housing">${['red','yellow','green'].map((color,i)=>`<div id="street-${n}-${i}" class="street-lamp ${color}" role="img" aria-label="Fahrzeugampel ${n===0?'links':'rechts'}: ${['Rot','Gelb','Grün'][i]}"></div>`).join('')}</div></div><div class="street-signal pedestrian" data-pair="${n}" tabindex="0" title="Fußgängerampel am selben Mast"><div class="signal-housing">${['red','green'].map((color,i)=>`<div role="img" id="pedestrian-${n}-${i}" class="street-lamp ${color}" aria-label="Zugehörige Fußgängerampel: ${i===0?'Rot':'Grün'}"><svg viewBox="0 0 24 24" aria-hidden="true">${pedestrianIcons[i]}</svg></div>`).join('')}</div></div></div>`).join('');
$('board-extras').innerHTML=extraLamps.map((l,i)=>`<div role="img" id="extra-${i}" class="board-lamp ${l.color} ${l.kind}" style="left:${l.x}%;top:${l.y}%" aria-label="LED${i+6}" title="LED${i+6}" ></div>`).join('');
$('board-keys').innerHTML=Array.from({length:4},(_,i)=>`<button class="module-key" id="key-${i}" style="top:${22+i*20}%" aria-label="Taster ${i+1}" aria-pressed="false" title="Taster ${i+1}"></button>`).join('');
const slbColumns=[7,6,5,4,3,2,1,0];
const slbLedColors=['red','yellow','green','blue','red','yellow','green','blue'];
$('slb-leds').innerHTML=slbColumns.map(i=>`<div id="slb-led-${i}" class="slb-led ${slbLedColors[i]}" role="img" aria-label="LED ${i}"></div>`).join('');
function toggleSwitchGraphic(i){return `<svg viewBox="0 0 64 80" aria-hidden="true" focusable="false">
<defs>
 <linearGradient id="washer-${i}" x1="0" y1="0" x2="0.8" y2="1"><stop stop-color="#fafaf4"/><stop offset=".25" stop-color="#b0b5b5"/><stop offset=".54" stop-color="#515a5e"/><stop offset=".8" stop-color="#d4d8d6"/><stop offset="1" stop-color="#4a5357"/></linearGradient>
 <linearGradient id="nut-${i}" x1="0" y1="0" x2=".7" y2="1"><stop stop-color="#f1f3ee"/><stop offset=".38" stop-color="#939fa3"/><stop offset=".52" stop-color="#e0e5df"/><stop offset=".8" stop-color="#657075"/><stop offset="1" stop-color="#363f44"/></linearGradient>
 <linearGradient id="lever-${i}"><stop stop-color="#414b51"/><stop offset=".22" stop-color="#a8b1b4"/><stop offset=".43" stop-color="#fffef2"/><stop offset=".58" stop-color="#dbe0dd"/><stop offset=".83" stop-color="#7c898e"/><stop offset="1" stop-color="#323c42"/></linearGradient>
</defs>
<ellipse cx="33" cy="51" rx="21" ry="8" fill="#10181d" opacity=".28"/>
<ellipse cx="32" cy="45" rx="20" ry="12" fill="#30393e"/>
<ellipse cx="32" cy="42" rx="20" ry="12" fill="url(#washer-${i})" stroke="#d9ded8" stroke-width=".8"/>
<path d="M17 36 L25 29 L40 30 L48 38 L41 48 L24 48 L16 41Z" fill="url(#nut-${i})" stroke="#3c474d" stroke-width="1.1"/>
<path d="M18 36 L26 30 L40 31 L46 38" fill="none" stroke="#ffffff" stroke-opacity=".65" stroke-width="1.3"/>
<ellipse cx="32" cy="39" rx="11" ry="8" fill="#182126" stroke="#c1c9c6" stroke-width="1.5"/>
<ellipse cx="32" cy="41" rx="8" ry="5" fill="#080e12"/>
<g class="slb-toggle-lever">
 <path d="M27 42 L27 12 Q27 7 32 7 Q37 7 37 12 L37 42 Q32 47 27 42Z" fill="url(#lever-${i})" stroke="#667278" stroke-width=".8"/>
 <path d="M30 13 L30 39" stroke="#ffffff" stroke-opacity=".65" stroke-width="1" stroke-linecap="round"/>
 <ellipse cx="32" cy="10" rx="4.6" ry="2.5" fill="#e6e9e2" stroke="#7d8a8c" stroke-width=".7"/>
</g>
</svg>`}
$('slb-switches').innerHTML=slbColumns.map(i=>`<button id="slb-switch-${i}" class="slb-switch" aria-label="Schalter S${i}" aria-pressed="false" title="Schalter S${i}">${toggleSwitchGraphic(i)}</button>`).join('');
for(const i of slbColumns)$('slb-switch-'+i).addEventListener('click',()=>act('slb_switch',{index:i,state:!state.slb_switch[i]}));
$('keypad-grid').innerHTML=['1','2','3','A','4','5','6','B','7','8','9','C','*','0','#','D'].map((label,i)=>`<button id="keypad-key-${i}" class="keypad-key" aria-label="Taste ${label}" aria-pressed="false">${label}</button>`).join('');
const heldKeys=new Set();
const heldKeyPadKeys=new Set();
function highlightPair(pair){for(const signal of document.querySelectorAll('.street-signal[data-pair]'))signal.classList.toggle('pair-highlight',signal.dataset.pair===pair)}
for(const signal of document.querySelectorAll('.street-signal[data-pair]')){
 signal.addEventListener('mouseenter',()=>highlightPair(signal.dataset.pair));signal.addEventListener('mouseleave',()=>highlightPair(null));
 signal.addEventListener('focus',()=>highlightPair(signal.dataset.pair));signal.addEventListener('blur',()=>highlightPair(null));
}
function setKey(i,pressed){if(heldKeys.has(i)===pressed)return;pressed?heldKeys.add(i):heldKeys.delete(i);$('key-'+i).setAttribute('aria-pressed',String(pressed));act('remote_switch',{index:i,state:pressed})}
function setKeyPadKey(i,pressed){if(heldKeyPadKeys.has(i)===pressed)return;pressed?heldKeyPadKeys.add(i):heldKeyPadKeys.delete(i);$('keypad-key-'+i).setAttribute('aria-pressed',String(pressed));act('keypad_key',{index:i,state:pressed})}
const heldMainKeys=new Set();
const mainKeySources={left:new Set(),right:new Set()};
function setMainKeys(updates,source='single'){
 const before=[...heldMainKeys].sort().join(',');
 for(const [side,pressed] of Object.entries(updates)){pressed?mainKeySources[side].add(source):mainKeySources[side].delete(source)}
 for(const side of ['left','right']){const pressed=mainKeySources[side].size>0;pressed?heldMainKeys.add(side):heldMainKeys.delete(side);$('main-key-'+side).setAttribute('aria-pressed',String(pressed))}
 $('main-key-both').setAttribute('aria-pressed',String(heldMainKeys.size===2));
 if(before!==[...heldMainKeys].sort().join(','))act('main_buttons',{states:{left:heldMainKeys.has('left'),right:heldMainKeys.has('right')}});
}
function setMainKey(side,pressed){setMainKeys({[side]:pressed})}
function releaseMainKeys(){for(const sources of Object.values(mainKeySources))sources.clear();setMainKeys({left:false,right:false})}
function bindMomentary(key,setPressed){
 key.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();key.focus();key.setPointerCapture(e.pointerId);setPressed(true)});
 for(const event of ['pointerup','pointercancel','lostpointercapture','blur'])key.addEventListener(event,()=>setPressed(false));
 key.addEventListener('keydown',e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();setPressed(true)}});
 key.addEventListener('keyup',e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();setPressed(false)}});
}
for(let i=0;i<4;i++)bindMomentary($('key-'+i),pressed=>setKey(i,pressed));
for(let i=0;i<16;i++)bindMomentary($('keypad-key-'+i),pressed=>setKeyPadKey(i,pressed));
for(const side of ['left','right'])bindMomentary($('main-key-'+side),pressed=>setMainKey(side,pressed));
bindMomentary($('main-key-both'),pressed=>setMainKeys({left:pressed,right:pressed},'both'));
window.addEventListener('blur',()=>{for(const i of [...heldKeys])setKey(i,false);for(const i of [...heldKeyPadKeys])setKeyPadKey(i,false);releaseMainKeys()});
function selectTab(tab){
 const card=tab.closest('.unit-card,.coupled-card'),viewTabs=[...tab.closest('[role=tablist]').querySelectorAll('[role=tab]')];
 if(card.id!=='module-2'){releaseMainKeys()}if(card.id!=='module-1'){for(const i of [...heldKeys])setKey(i,false)}
 for(const item of viewTabs){const selected=item===tab;item.setAttribute('aria-selected',String(selected));item.tabIndex=selected?0:-1;$(item.getAttribute('aria-controls')).hidden=!selected}
 scheduleCable();
}
for(const tablist of document.querySelectorAll('[role=tablist]')){const viewTabs=[...tablist.querySelectorAll('[role=tab]')];for(const tab of viewTabs){
 tab.addEventListener('click',()=>selectTab(tab));
 tab.addEventListener('keydown',event=>{const index=viewTabs.indexOf(tab);let target;if(event.key==='ArrowRight')target=viewTabs[(index+1)%viewTabs.length];else if(event.key==='ArrowLeft')target=viewTabs[(index-1+viewTabs.length)%viewTabs.length];else if(event.key==='Home')target=viewTabs[0];else if(event.key==='End')target=viewTabs[viewTabs.length-1];if(target){event.preventDefault();selectTab(target);target.focus()}});
}}
function showLamp(id,on){const lamp=$(id);lamp.classList.toggle('on',on);lamp.setAttribute('title',lamp.getAttribute('aria-label')+(on?' · ein':' · aus'))}
function renderConnection(id,name,connected){
 const button=$(id+'-toggle');button.setAttribute('aria-pressed',String(connected));
 $(id+'-status').textContent=connected?'Verbunden':'Getrennt';
 button.title=connected?name+' von MiniCtrlBox trennen':name+' mit MiniCtrlBox verbinden';
}
let taskRun=null,lastTaskPaint=-Infinity;
let displayedTasks=null, frozenTasks=null;
const knownTasks=new Map();
function renderTaskStates(tasks,heap){
 $('task-memory').textContent=heap?.total?'Heap-Modell · '+heap.free.toLocaleString('de-DE')+' von '+heap.total.toLocaleString('de-DE')+' B frei · Stack nach Desktop-Stichproben':'';
 const names={active:'Aktiv',ready:'Bereit',blocked:'Blockiert',paused:'Pausiert',ended:'Beendet'};
 const warning=$('task-deadlock');
 const cycle=tasks.filter(t=>t.deadlock).map(t=>t.name);
 const message=cycle.length?'Deadlock · '+cycle.join(', ')+' – gegenseitiges oder eigenes Warten auf Mutex ohne Zeitlimit.':'';
 if(warning.textContent!==message)warning.textContent=message;
 warning.hidden=!message;
 const cards=tasks.map(t=>{
  const card=document.createElement('div');
  card.className='thread-state';
  card.dataset.state=t.deadlock?'deadlock':t.status;
  const line=(tag,text)=>{
   const el=document.createElement(tag);
   el.textContent=text;
   card.append(el);
  };
  line('b',t.name+' · '+names[t.status]);
  if(t.priority>t.base)line('strong','Priorität '+t.base+' → '+t.priority+' (geerbt)');
  else line('span','Priorität '+t.priority);
  if(t.stack)line('span','Stack · '+t.peak+' / '+t.stack+' B');
  if(t.starved_ms)line('strong','Starvation? Seit '+Math.floor(t.starved_ms/1000)+' s bereit');
  if(t.notify)line('span','Wartet auf Benachrichtigung');
  else if(t.mask)line('span',t.resource+' · '+(t.all?'alle':'mind. ein Bit')+' · 0x'+t.count.toString(16)+' / 0x'+t.mask.toString(16));
  else if(t.resource){
   const owner=tasks.find(other=>other.id===t.owner);
   const resource=t.resource.replace('Binary','Binärsemaphor').replace('Counting','Zählsemaphor');
   line('span',resource+(owner?' → '+owner.name:' · '+t.count+'/'+t.capacity));
   if(t.resource.startsWith('Queue'))line('span',t.sending?'Wartet auf Platz':'Wartet auf Nachricht');
   if(owner && owner.base<t.priority && !t.deadlock)line('strong','Prioritätsinversion');
  }else if(t.status==='blocked')line('span','Zeitverzögerung');
  return card;
 });
 $('task-states').replaceChildren(...cards);
}
function renderTaskTrace(trace,now,recordedFrom,run,force=false){
 const states=state.task_states||[];
 const empty=!trace.length&&!states.length;
 if(run!==taskRun||empty){
  knownTasks.clear();
  taskRun=run;
  lastTaskPaint=-Infinity;
  displayedTasks=frozenTasks=null;
  updateTaskFreezeButton();
 }
 $('task-schedule').hidden=empty;
 const chart=$('task-trace');
 if(empty){
  if(chart.firstChild)chart.replaceChildren();
  if($('task-states').firstChild)renderTaskStates([]);
  return;
 }
 for(const {id,name,priority} of trace)knownTasks.set(id,{id,name,priority});
 knownTasks.set(0,{id:0,name:'loopTask',priority:1});
 if(states.length){
  knownTasks.clear();
  for(const t of [...trace,...states])knownTasks.set(t.id,t);
 }
 if(frozenTasks && !force)return;
 const paintTime=performance.now();
 if(!force && paintTime-lastTaskPaint<100)return;
 lastTaskPaint=paintTime;
 const taskWindowUs=Number($('task-window').value);
 const frame=frozenTasks||{trace,now,recordedFrom,tasks:[...knownTasks.values()],run,states,heap:{free:state.heap_free,total:state.heap_total}};
 renderTaskStates(frame.states,frame.heap);
 displayedTasks=frame;
 ({trace,now,recordedFrom}=frame);
 const start=now-taskWindowUs;
 const position=time=>Math.max(0,Math.min(100,(time-start)/taskWindowUs*100));
 const intervalsById=new Map();
 let previousEnd=Math.max(start,recordedFrom);
 const idle=[];
 for(const task of trace){
  const end=task.end_us<0?now:task.end_us;
  if(end<start||task.start_us>now)continue;
  if(task.start_us>previousEnd)idle.push({start_us:previousEnd,end:task.start_us});
  previousEnd=Math.max(previousEnd,end);
  if(!intervalsById.has(task.id))intervalsById.set(task.id,[]);
  intervalsById.get(task.id).push({...task,end});
 }
 if(previousEnd<now)idle.push({start_us:previousEnd,end:now});
 intervalsById.set(-1,idle);
 const summary=$('task-interruption');
 const interruption=trace.findLast(entry=>entry.interrupted_by&&entry.end_us>=start);
 summary.hidden=!interruption;
 summary.textContent=interruption?interruption.interrupted_by+' unterbricht '+interruption.name+'.':'';
 const timeFormat=new Intl.NumberFormat('de-DE',{maximumFractionDigits:1});
 const ms=time=>timeFormat.format(time/1000);
 const tasks=[...frame.tasks].sort((a,b)=>a.id-b.id);
 tasks.push({id:-1,name:'Leerlauf'});
 chart.style.setProperty('--tick-width','12.5%');
 const lanes=tasks.map(task=>{
  const lane=document.createElement('div');lane.className='task-lane';
  const label=document.createElement('div');label.className='task-label';label.textContent=task.name;
  const priority=document.createElement('span');priority.className='task-priority';
  priority.textContent=task.id===-1?'Kein Task aktiv':'Priorität '+task.priority;label.append(priority);
  const track=document.createElement('div');track.className='task-track';
  if(recordedFrom>start){
   const gap=document.createElement('span');gap.className='task-unrecorded';
   gap.style.width=position(recordedFrom)+'%';gap.setAttribute('aria-hidden','true');track.append(gap);
  }
  for(const interval of intervalsById.get(task.id)||[]){
   const period=document.createElement('span');period.className='task-period';
   if(task.id===0)period.classList.add('task-main');
   if(task.id===-1)period.classList.add('task-idle');
   period.style.left=position(interval.start_us)+'%';
   period.style.width=(position(interval.end)-position(interval.start_us))+'%';
   period.title=task.name+' · '+ms(interval.start_us)+' bis '+ms(interval.end)+' ms seit Start';
   if(interval.interrupted_by){
    period.classList.add('interrupted');
    period.title+=' · unterbrochen durch '+interval.interrupted_by;
   }
   period.setAttribute('role','img');period.setAttribute('aria-label',period.title);
   track.append(period);
  }
  lane.append(label,track);
  return lane;
 });
 const axis=document.createElement('div');axis.className='task-axis';
 const axisLabel=document.createElement('span');axisLabel.textContent='Zeit (ms)';
 const ticks=document.createElement('div');ticks.className='task-ticks';
 for(let index=0;index<=4;index++){
  const tick=document.createElement('span');tick.className='task-tick';
  tick.style.left=(index*25)+'%';
  tick.textContent=index===4?(frozenTasks?'Aufnahme':'Jetzt'):String((-taskWindowUs+taskWindowUs*index/4)/1000);
  ticks.append(tick);
 }
 axis.append(axisLabel,ticks);chart.replaceChildren(...lanes,axis);
}
function updateTaskFreezeButton(){
 const button=$('task-freeze');
 button.setAttribute('aria-pressed',String(!!frozenTasks));
 button.textContent=frozenTasks?'Live weiter':'Ansicht anhalten';
}
function repaintTaskTrace(){
 renderTaskTrace(state.task_trace||[],state.task_clock_us||0,state.task_trace_start_us||0,state.task_process_id??null,true);
}
$('task-window').addEventListener('change',repaintTaskTrace);
$('task-freeze').addEventListener('click',()=>{
 frozenTasks=frozenTasks?null:displayedTasks;
 updateTaskFreezeButton();
 repaintTaskTrace();
});
function render(){
 renderTaskTrace(state.task_trace||[],state.task_clock_us||0,state.task_trace_start_us||0,state.task_process_id??null);
 const coupledModule=state.module_connected?'module2':state.slb_connected?'module3':state.keypad_connected?'module4':null;syncCoupling(coupledModule);$('connection-layout').classList.toggle('coupled',!!coupledModule);$('connection-layout').setAttribute('aria-label',coupledModule?couplingPartners[coupledModule].title:'MiniCtrlBox und Erweiterungen');
 const connected=state.module_connected;renderConnection('connection','Kreuzungsmodul',connected);
 $('module-2').classList.toggle('linked',connected);$('module-2').classList.toggle('unlinked',!connected);$('module-2-status').textContent=connected?'Mit MiniCtrlBox verbunden · betriebsbereit':'Nicht verbunden · inaktiv';
 const slbConnected=state.slb_connected;renderConnection('slb-connection','SwitchLEDBoard',slbConnected);$('module-3').classList.toggle('linked',slbConnected);$('module-3').classList.toggle('unlinked',!slbConnected);$('module-3-status').textContent=slbConnected?'Mit MiniCtrlBox verbunden · betriebsbereit':'Nicht verbunden · inaktiv';
 state.slb_led.forEach((on,i)=>showLamp('slb-led-'+i,on));state.slb_switch.forEach((on,i)=>{const control=$('slb-switch-'+i);control.setAttribute('aria-pressed',String(on));control.disabled=!slbConnected});$('slb-interrupt').textContent='Interrupt: 0b'+state.slb_interrupt.toString(2).padStart(8,'0');
 const keypadConnected=state.keypad_connected;renderConnection('keypad-connection','Tastaturmodul',keypadConnected);$('module-4').classList.toggle('linked',keypadConnected);$('module-4').classList.toggle('unlinked',!keypadConnected);$('module-4-status').textContent=keypadConnected?'Mit MiniCtrlBox verbunden · betriebsbereit':'Nicht verbunden · inaktiv';state.keypad_led.forEach((on,i)=>$('keypad-led-'+i).classList.toggle('on',on));for(let i=0;i<16;i++){const key=$('keypad-key-'+i);key.disabled=!keypadConnected;key.setAttribute('aria-pressed',String(state.keypad_key===i))}$('keypad-beeper').classList.toggle('on',state.keypad_beeper);
 for(const input of [...couplingPartners.module2.view.querySelectorAll('.module-key'),...couplingPartners.module2.settings.querySelectorAll('button,input')])input.disabled=!connected;
 $('street-scene').classList.toggle('inactive',!connected);
 streetSignals.forEach((signal,n)=>state[signal.channel].forEach((on,i)=>showLamp('street-'+n+'-'+i,on)));
 pedestrianSignals.forEach((signal,n)=>signal.leds.forEach((led,i)=>{const lamp=$('pedestrian-'+n+'-'+i);showLamp(lamp.id,state.remote_led[led]);lamp.setAttribute('aria-pressed',String(state.remote_led[led]))}));
 if(!connected){heldKeys.clear();for(let i=0;i<4;i++)$('key-'+i).setAttribute('aria-pressed','false')}
 const programText=state.program_running?'Anwenderprogramm läuft':'Kein Anwenderprogramm läuft';
 $('phase').textContent=programText;
 const projectPath=state.program_path||'';
 const projectName=projectPath.split(/[\\/]/).filter(Boolean).pop()||'';
 if($('project-name').title!==projectPath){
  $('project-name').textContent=projectName;
  $('project-name').title=projectPath;
 }
 const runStatus=state.program_error?'Programmfehler':state.program_running?'Programm läuft':'Kein Programm aktiv';
 const banner=$('program-banner');
 if(banner.textContent!==runStatus)banner.textContent=runStatus;
 banner.classList.toggle('running',state.program_running&&!state.program_error);
 $('program-status').textContent=state.program_error||programText;$('program-stop').disabled=!state.program_running;
 $('twin-restart').disabled=twinRestarting||!!state.program_debug;
 if(!$('program-path').dataset.initialized){$('program-path').value=state.program_path;$('program-path').dataset.initialized='true'}
 state.ew.forEach((on,i)=>showLamp('lamp-h-'+i,on));state.ns.forEach((on,i)=>showLamp('lamp-v-'+i,on));
 state.remote_led.forEach((on,i)=>{$('extra-'+i).classList.toggle('on',on);$('extra-'+i).setAttribute('aria-pressed',String(on))});
 for(let i=0;i<2;i++){const channels=state.local.slice(i*3,i*3+3),color=`rgb(${channels.map(on=>on?255:0).join(',')})`,led=$('unit-rgb-'+i),on=channels.some(Boolean);led.style.setProperty('--rgb',on?color:'#262827');led.classList.toggle('on',on);led.setAttribute('aria-label',`RGB-LED ${i}: ${on?channels.map((v,j)=>v?['Rot','Grün','Blau'][j]:null).filter(Boolean).join(' + '):'aus'}`)}
 $('interrupt').textContent='Interrupt: 0b'+state.interrupt.toString(2).padStart(8,'0');$('oled').textContent=state.oled.join('\n');$('projectState').textContent='EEPROM: '+(state.project||'leer');$('canState').textContent='CAN empfangen: '+(state.can||'—');
 $('eepromBytes').textContent='EEPROM Bytes 0–15: '+state.eeprom_bytes.map(value=>value.toString(16).padStart(2,'0')).join(' ');
 $('oled-zoom-text').textContent=state.oled.join('\n');
 $('servoState').textContent=`${state.servo_angle}° / ${state.servo_us} µs`;$('sensorState').textContent=`${state.temperature} °C | ${state.humidity} % | ${state.co2} ppm`;
 $('relais').checked=state.actors.relais;$('buzzer').checked=state.actors.buzzer;$('actorLed').checked=state.actors.led;
}
const liveStates=new EventSource('/api/events');
liveStates.onerror=()=>{
 $('program-banner').textContent='Verbindung unterbrochen';
 $('program-banner').classList.remove('running');
};
liveStates.onmessage=event=>{state=JSON.parse(event.data);render()};
// EventSource reconnects automatically; no independent slow polling clock.
</script></body></html>"""


CONTROLLER = None
CONTROLLER_LOCK = RLock()


class SimulationServer(ThreadingHTTPServer):
    # Windows SO_REUSEADDR can let two live simulators bind the same port.
    allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, *args, **kwargs):
        self.stream_stop = Event()
        super().__init__(*args, **kwargs)

    def server_close(self):
        self.stream_stop.set()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    # Small live updates must not wait for TCP packet batching.
    disable_nagle_algorithm = True

    def do_GET(self):
        if self.path == "/":
            self._send(200, HTML.encode(), "text/html; charset=utf-8")
        elif self.path == "/api/state":
            with CONTROLLER_LOCK:
                state = CONTROLLER.state()
            self._json(200, state)
        elif self.path == "/api/events":
            self._events()
        else:
            self._json(404, {"error": "Nicht gefunden"})

    def _events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        previous = None
        heartbeat = time.monotonic()
        try:
            while not self.server.stream_stop.is_set():
                with CONTROLLER_LOCK:
                    payload = json.dumps(CONTROLLER.state(), separators=(",", ":")).encode()
                if payload != previous:
                    self.wfile.write(b"data: " + payload + b"\n\n")
                    self.wfile.flush()
                    previous = payload
                    heartbeat = time.monotonic()
                elif time.monotonic() - heartbeat >= 15:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    heartbeat = time.monotonic()
                self.server.stream_stop.wait(.005)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_POST(self):
        if self.path != "/api/action":
            self._json(404, {"error": "Nicht gefunden"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length) or b"{}")
            with CONTROLLER_LOCK:
                CONTROLLER.action(data)
                state = CONTROLLER.state()
            self._json(200, state)
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            self._json(400, {"error": str(error)})

    def _json(self, status: int, data: dict) -> None:
        self._send(status, json.dumps(data).encode(), "application/json")

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def main() -> None:
    global CONTROLLER
    parser = argparse.ArgumentParser(description="MiniCtrlBox Digital Twin")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--auto-port", action="store_true", help="Bei belegtem Wunschport einen freien Port verwenden")
    parser.add_argument("--project-root", default=str(Path.cwd()))
    args = parser.parse_args()
    CONTROLLER = SimulationController(args.project_root)
    address = (args.host, args.port)
    try:
        server = SimulationServer(address, Handler)
    except OSError as error:
        # Windows may report exclusive/reserved ports as WSAEACCES (10013).
        unavailable = error.errno == errno.EADDRINUSE or getattr(error, "winerror", None) in (10048, 10013)
        if not args.auto_port or not args.port or not unavailable:
            raise
        server = SimulationServer((args.host, 0), Handler)
    port = server.server_address[1]
    print("MCB_READY " + json.dumps({"port": port}), flush=True)
    print(f"Simulation laeuft auf http://{args.host}:{port}", flush=True)
    print("Beenden mit Strg+C", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSimulation beendet")
    finally:
        CONTROLLER.program.stop()
        server.server_close()


if __name__ == "__main__":
    main()
