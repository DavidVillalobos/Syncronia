"""Local, single-operator Govee DIY controller."""
import json
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

from .beat import Transport
from .controller import LightController
from .device_registry import DeviceRegistry
from .govee_client import GoveeClient


class Board:
    def __init__(self, client: GoveeClient, path: Path):
        self.client = client
        self.path = path
        self.catalog = {}
        self.device_profiles = {}
        self.device_scenes = {}
        self.device_profiles_time = 0
        self.snapshots = None
        self.catalog_time = {}
        self.workers = ThreadPoolExecutor(max_workers=16, thread_name_prefix="govee")
        self.state = json.loads(path.read_text()) if path.exists() else {
            "lights": {}, "pads": {}
        }

        # Older boards stored one assignment per device. Preserve the original
        # file before promoting the first configured effect to a global pad.
        if any("effects" in pad for pad in self.state["pads"].values()):
            backup = path.with_suffix(".json.legacy")
            if not backup.exists():
                backup.write_bytes(path.read_bytes())
            for pad in self.state["pads"].values():
                if "effects" in pad:
                    pad["effect"] = next(iter(pad.pop("effects").values()), None)
            self.save(**self.state)
        self.state.setdefault("zones", {})

    def save(self, lights, pads, zones=None):
        state = dict(lights=lights, pads=pads, zones=self.state.get("zones", {}) if zones is None else zones)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(state, ensure_ascii=False, indent=2))
        temp.replace(self.path)
        self.state = state
        return state

    def load_snapshots(self):
        # Snapshot IDs belong to one device, even for identical models.
        catalog = {}
        for device in DeviceRegistry(self.client).refresh():
            names = {}
            for cap in device.capabilities:
                if cap.instance != "snapshot":
                    continue
                for opt in cap.parameters.get("options") or []:
                    name = (opt.get("name") or "").strip()
                    if name and opt.get("value") is not None:
                        names.setdefault(name, []).append(opt["value"])
            catalog[device.device_id] = names
        self.snapshots = catalog

    def device_detail(self, key):
        """Live capability descriptor for the manually registered device."""
        light = self.state["lights"].get(key)
        if not light:
            raise ValueError("Dispositivo no encontrado.")
        now = time.monotonic()
        if not self.device_profiles or now - self.device_profiles_time > 60:
            raw, _, _ = self.client.get_devices()
            self.device_profiles = {(d.get("device"), d.get("sku")): d for d in raw}
            self.device_profiles_time = now
            self.device_scenes.clear()
        item = self.device_profiles.get((key, light["sku"]))
        if item is None:
            raise ValueError("La API de Govee no devolvió capacidades para esta luz.")
        capabilities = item.get("capabilities") or []
        # Scene catalogs can be separate from the device capability response.
        if key not in self.device_scenes:
            found = {}
            for getter in (self.client.get_scenes, self.client.get_diy_scenes):
                try:
                    payload, _, _ = getter(light["sku"], key)
                    for cap in payload.get("capabilities", []):
                        if cap.get("type") not in ("devices.capabilities.dynamic_scene", "devices.capabilities.diy_color_setting"):
                            continue
                        instance = cap.get("instance")
                        if instance not in ("lightScene", "diyScene", "snapshot"):
                            continue
                        options = (cap.get("parameters") or {}).get("options") or []
                        if isinstance(options, list):
                            found.setdefault(instance, []).extend(
                                dict(o, capabilityType=cap["type"]) for o in options if isinstance(o, dict) and "value" in o
                            )
                except Exception:
                    # Catalog failure should not disable basic controls.
                    continue
            self.device_scenes[key] = found
        supported = {}
        types = {}
        for cap in capabilities:
            types[cap.get("instance", "")] = cap.get("type")
            supported[cap.get("instance", "")] = cap.get("parameters") or {}
        segment_ranges = []
        for instance in ("segmentedColorRgb", "segmentedBrightness"):
            for field in supported.get(instance, {}).get("fields", []):
                if field.get("fieldName") == "segment":
                    bounds = field.get("elementRange") or {}
                    if isinstance(bounds.get("min"), int) and isinstance(bounds.get("max"), int):
                        segment_ranges.append([bounds["min"], bounds["max"]])
        segments = (list(range(segment_ranges[0][0], segment_ranges[0][1] + 1))
                    if segment_ranges and 0 <= segment_ranges[0][1] - segment_ranges[0][0] < 64 else [])
        scenes = {}
        for instance in ("lightScene", "diyScene", "snapshot"):
            options = supported.get(instance, {}).get("options") or []
            merged = [dict(o, capabilityType=types.get(instance) or "devices.capabilities.dynamic_scene") for o in options if isinstance(o, dict) and "value" in o]
            for option in self.device_scenes.get(key, {}).get(instance, []):
                if option not in merged:
                    merged.append(option)
            if merged:
                scenes[instance] = merged
                supported.setdefault(instance, {})
        return {"id": key, "name": light["name"], "sku": light["sku"],
                "capabilities": list(supported), "segments": segments,
                "scenes": scenes, "parameters": supported,
                "music": supported.get("musicMode", {}) if types.get("musicMode") == "devices.capabilities.music_setting" else {}}

    def prepare_control(self, body):
        key = body.get("id")
        detail = self.device_detail(key)
        instance = body.get("instance")
        allowed = {
            "powerSwitch": "devices.capabilities.on_off",
            "brightness": "devices.capabilities.range",
            "colorRgb": "devices.capabilities.color_setting",
            "segmentedColorRgb": "devices.capabilities.segment_color_setting",
            "segmentedBrightness": "devices.capabilities.segment_color_setting",
            "lightScene": "devices.capabilities.dynamic_scene",
            "diyScene": "devices.capabilities.dynamic_scene",
            "snapshot": "devices.capabilities.dynamic_scene",
            "musicMode": "devices.capabilities.music_setting",
        }
        if instance not in allowed or instance not in detail["capabilities"]:
            raise ValueError("La luz no anuncia esta capacidad.")
        value = body.get("value")
        if instance == "powerSwitch":
            if type(value) is not bool:
                raise ValueError("Encendido inválido.")
            value = int(value)
        elif instance == "brightness":
            bounds = detail["parameters"].get(instance, {}).get("range") or {}
            if type(value) is not int or not bounds.get("min", 0) <= value <= bounds.get("max", 100):
                raise ValueError("Brillo fuera de rango.")
        elif instance == "colorRgb":
            if type(value) is not int or not 0 <= value <= 0xFFFFFF:
                raise ValueError("Color inválido.")
        elif instance in ("segmentedColorRgb", "segmentedBrightness"):
            if not isinstance(value, dict) or not isinstance(value.get("segment"), list):
                raise ValueError("Segmentos inválidos.")
            indexes = value["segment"]
            if not indexes or not detail["segments"] or any(type(n) is not int or n not in detail["segments"] for n in indexes):
                raise ValueError("Índices de segmento fuera de rango o desconocidos.")
            field = "rgb" if instance == "segmentedColorRgb" else "brightness"
            amount = value.get(field)
            limit = 0xFFFFFF if field == "rgb" else 100
            if type(amount) is not int or not 0 <= amount <= limit:
                raise ValueError("Valor de segmento inválido.")
            value = {"segment": sorted(set(indexes)), field: amount}
        elif instance == "musicMode":
            value = self.validate_music(detail["music"], value)
        else:
            options = detail["scenes"].get(instance, [])
            matches = [option for option in options if option.get("value") == value]
            if not matches:
                raise ValueError("Selecciona una escena anunciada por Govee.")
            allowed[instance] = matches[-1]["capabilityType"]
        return detail["sku"], key, allowed[instance], instance, value

    @staticmethod
    def validate_music(parameters, value):
        if not isinstance(value, dict) or not parameters:
            raise ValueError("Modo musical no disponible.")
        fields = {f["fieldName"]: f for f in (parameters.get("fields") or [])}
        if "musicMode" not in fields or "musicMode" not in value or set(value) - fields.keys():
            raise ValueError("Modo musical inválido.")
        for name, field in fields.items():
            if name not in value:
                if field.get("required"):
                    raise ValueError(f"Falta {name}.")
                continue
            item = value[name]
            if field.get("dataType") == "ENUM":
                valid = any(type(item) is type(o.get("value")) and item == o.get("value")
                            for o in field.get("options", []))
            elif field.get("dataType") == "INTEGER":
                bounds = field.get("range") or {}
                valid = type(item) is int and bounds.get("min", 0) <= item <= bounds.get("max", 0)
            else:
                valid = False
            if not valid:
                raise ValueError(f"Valor inválido para {name}.")
        return value

    def device_control(self, body):
        self.client.control(*self.prepare_control(body))
        return {"ok": True, "message": "Comando aceptado por Govee; estado físico no confirmado."}

    def zone_request(self, action, body):
        # A device belongs to only one zone, so applying all cannot send conflicting modes.
        zones = json.loads(json.dumps(self.state.get("zones", {})))
        name = body.get("zone")
        if action == "zone-save":
            if not isinstance(name, str) or not name.strip() or len(name) > 40:
                raise ValueError("Nombre de zona inválido.")
            name = name.strip()
            key = body.get("id")
            commands = body.get("commands")
            if not isinstance(commands, list) or not 1 <= len(commands) <= 64:
                raise ValueError("Selecciona una configuración válida.")
            for command in commands:
                self.prepare_control(dict(command, id=key))
            for members in zones.values():
                members.pop(key, None)
            zones.setdefault(name, {})[key] = commands
        elif action == "zone-remove":
            if name not in zones or body.get("id") not in zones[name]:
                raise ValueError("Luz no encontrada en la zona.")
            del zones[name][body["id"]]
        elif action == "zone-apply":
            if name is not None and name not in zones:
                raise ValueError("Zona no encontrada.")
            members = zones[name] if name else {k: v for z in zones.values() for k, v in z.items()}
            if not members:
                raise ValueError("No hay luces configuradas.")
            # Validate against current capabilities before sending to any device.
            prepared, results = {}, {}
            for key, commands in members.items():
                try:
                    prepared[key] = [self.prepare_control(dict(c, id=key)) for c in commands]
                except Exception as exc:
                    results[key] = {"ok": False, "message": str(exc)}
            def send(key):
                try:
                    for arguments in prepared[key]:
                        self.client.control(*arguments)
                    return {"ok": True, "message": "Comandos aceptados"}
                except Exception as exc:
                    return {"ok": False, "message": str(exc)}
            results.update(zip(prepared, self.workers.map(send, prepared)))
            return results
        zones = {k: v for k, v in zones.items() if v}
        return self.save(self.state["lights"], self.state["pads"], zones)

    def request(self, action, body):
        lights = self.state["lights"].copy()
        pads = self.state["pads"].copy()
        if action in ("zone-save", "zone-remove", "zone-apply"):
            return self.zone_request(action, body)
        if action == "device-detail":
            return self.device_detail(body.get("id"))
        if action == "device-control":
            return self.device_control(body)
        if action == "state":
            return self.state
        if action == "snapshots":
            self.load_snapshots()
            return {key: {name: len(values) for name, values in
                          self.snapshots.get(key, {}).items()} for key in lights}
        if action == "sync":
            self.snapshots = None
            self.device_profiles.clear()
            self.device_scenes.clear()
            for device in DeviceRegistry(self.client).refresh():
                if device.device_id and device.sku:
                    lights.setdefault(device.device_id, dict(name=device.name, sku=device.sku))
            self.catalog.clear()
            return self.save(lights, pads)
        if action == "device":
            self.snapshots = None
            self.device_profiles.clear()
            self.device_scenes.clear()
            old = body.get("old")
            key, name, sku = (body[k].strip() for k in ("id", "name", "sku"))
            if not all((key, name, sku)):
                raise ValueError("Completa todos los campos.")
            if any(k != old and k.casefold() == key.casefold() for k in lights):
                raise ValueError("Ya existe una luz con ese ID.")
            if old:
                previous = lights.pop(old)
                if old != key or previous["sku"] != sku:
                    self.catalog.pop(old, None)
            lights[key] = dict(name=name, sku=sku)
            zones = json.loads(json.dumps(self.state.get("zones", {})))
            if old and (old != key or previous["sku"] != sku):
                for members in zones.values():
                    members.pop(old, None)
            return self.save(lights, pads, {k: v for k, v in zones.items() if v})

        if action == "catalog":
            def fetch(key):
                try:
                    payload, _, _ = self.client.get_diy_scenes(lights[key]["sku"], key)
                    return dict(options=[
                        opt for scene in LightController.diy_instances(payload)
                        for opt in scene.get("options", []) if "value" in opt
                    ])
                except Exception as exc:
                    return dict(error=str(exc))

            now = time.monotonic()
            pending = [key for key in lights if key not in self.catalog
                       or body.get("refresh") or now - self.catalog_time[key] >= 60]
            result = {key: dict(options=self.catalog.get(key, [])) for key in lights}
            for key, entry in zip(pending, self.workers.map(fetch, pending)):
                if "options" in entry:
                    self.catalog[key] = entry["options"]
                    self.catalog_time[key] = now
                result[key].update(entry)
            return result

        index = str(body["index"])
        if index not in map(str, range(16)):
            raise ValueError("Pad inválido.")
        effect = pads.get(index, {}).get("effect")
        if action == "assign":
            option = body["effect"]
            if option and option.get("instance") == "snapshot":
                name = option["name"]
                if not any(name in names for names in (self.snapshots or {}).values()):
                    raise ValueError("Actualiza los snapshots.")
                option = dict(instance="snapshot", name=name)
            elif option is not None and option != effect and not any(
                option in options for options in self.catalog.values()
            ):
                raise ValueError("Actualiza la lista DIY.")
            pads[index] = dict(label=body["label"].strip()[:32], effect=option)
            return self.save(lights, pads)
        if action not in ("play", "queue"):
            raise ValueError("Acción desconocida.")
        ids = list(dict.fromkeys(body["ids"]))
        if not ids or not all(k in lights for k in ids):
            raise ValueError("Selecciona al menos una luz válida.")
        if effect is None:
            raise ValueError("Pad sin asignar.")
        snapshot = effect.get("instance") == "snapshot"
        if snapshot and self.snapshots is None:
            self.load_snapshots()

        # Capture the selection, mapping and snapshot IDs before the deadline.
        snapshots = self.snapshots

        def send(key):
            light = lights[key]
            try:
                if snapshot:
                    values = snapshots.get(key, {}).get(effect["name"], [])
                    if len(values) != 1:
                        reason = "duplicado" if values else "no disponible"
                        return f"{light['name']}: snapshot {effect['name']} {reason}"
                    value = values[0]
                else:
                    value = effect["value"]
                self.client.control(light["sku"], key, "devices.capabilities.dynamic_scene",
                                    "snapshot" if snapshot else "diyScene", value)
                message = "✓ " + str(effect.get("name") or "DIY")
            except Exception as exc:
                message = str(exc)
            return f"{light['name']}: {message}"

        # Dispatch together, but report in selection order.
        def dispatch():
            return list(self.workers.map(send, ids))

        return dispatch if action == "queue" else dispatch()


def serve(client):
    board = Board(client, Path(__file__).resolve().parents[1] / "data/launchpad.json")
    lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_request(self, code="-", size="-"):
            if self.path != "/beat" or code != 200:
                super().log_request(code, size)

        def reply(self, data, mime="application/json", status=200):
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path != "/":
                return self.send_error(404)
            self.reply(Path(__file__).with_suffix(".html").read_bytes(), "text/html")

        def do_POST(self):
            if (self.headers.get("Origin") != origin or
                    self.headers.get("Host") != origin.split("//")[1] or
                    self.headers.get("Content-Type") != "application/json"):
                return self.send_error(403)
            try:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                action = self.path[1:]
                if action in ("beat", "tempo", "auto", "cancel"):
                    result = transport.request(action, body)
                else:
                    with lock:
                        if action in ("device-control", "zone-apply"):
                            # Do not let a queued DJ effect overwrite a listening configuration.
                            with transport.lock:
                                if transport.sending:
                                    raise ValueError("Espera a que termine el efecto DJ.")
                                transport.cancel("Entrada cancelada al usar control de luces.")
                        result = board.request(action, body)
                        if action == "queue":
                            result = transport.request(action, body, result)
                self.reply(json.dumps(result).encode())
            except Exception as exc:
                self.reply(json.dumps(str(exc)).encode(), status=400)

    with board.workers, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, Transport() as transport:
        origin = f"http://127.0.0.1:{server.server_port}"
        print(origin, flush=True)
        webbrowser.open(origin)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
