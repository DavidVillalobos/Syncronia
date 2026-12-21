"""Local transport. Link is read-only and confined to the clock thread."""
import asyncio
import math
import time
from threading import Event, Lock, Thread


class Transport:
    def __init__(self):
        self.lock = Lock()
        self.stop = Event()
        self.thread = Thread(target=lambda: asyncio.run(self.run()), daemon=True)
        self.manual = False
        self.linked = False
        self.available = False
        self.peers = 0
        self.bpm = 120.
        self.anchor = time.monotonic()
        self.position = 0.
        self.pending = None
        self.sending = False
        self.message = ""

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join()

    def beat(self, now):
        return self.position + (now - self.anchor) * self.bpm / 60

    def cancel(self, reason):
        if self.pending:
            self.pending = None
            self.message = reason

    def request(self, action, body, send=None):
        with self.lock:
            now = time.monotonic()
            beat = self.beat(now)
            if action == "tempo":
                bpm = float(body["bpm"])
                if not 30 <= bpm <= 300:
                    raise ValueError("Usa de 30 a 300 BPM.")
                if self.linked or body.get("reset"):
                    self.cancel("Entrada cancelada al cambiar la referencia.")
                self.manual, self.linked = True, False
                self.position = 0. if body.get("reset") else beat
                self.anchor, self.bpm = now, bpm
            elif action == "auto":
                self.manual = False
            elif action == "cancel":
                self.cancel("Entrada cancelada.")
            elif action == "queue":
                grid = body["grid"]
                if grid not in (1, 4, 16, 32) or not send:
                    raise ValueError("Intervalo inválido.")
                if self.sending:
                    raise ValueError("Espera al envío actual.")
                target = (math.floor(beat / grid) + 1) * grid
                self.pending = (target, body["index"], send)
                self.message = ""
            elif action != "beat":
                raise ValueError("Acción desconocida.")
            return dict(beat=self.beat(now), bpm=self.bpm, linked=self.linked,
                        manual=self.manual, available=self.available, peers=self.peers,
                        pending=self.pending[:2] if self.pending else None,
                        sending=self.sending, message=self.message)

    def tick(self, now, sample):
        with self.lock:
            self.available = sample is not None
            self.peers = sample[0] if sample else 0
            linked = self.peers > 0 and not self.manual
            previous = self.beat(now)
            if linked != self.linked:
                self.cancel("Referencia cambiada. Vuelve a elegir el efecto.")
                self.position, self.anchor = previous, now
                self.linked = linked
            if linked:
                _, self.position, self.bpm = sample
                self.anchor = now
                if abs(self.position - previous) > .5:
                    self.cancel("Salto de Link. Vuelve a elegir el efecto.")
            if self.pending:
                target, _, send = self.pending
                late = self.beat(now) - target
                if late > .25:
                    self.cancel("Entrada vencida. Vuelve a elegir el efecto.")
                elif late >= 0:
                    self.pending = None
                    self.sending = True
                    return send

    def deliver(self, send):
        try:
            message = " · ".join(send())
        except Exception as exc:
            message = str(exc)
        with self.lock:
            self.message, self.sending = message, False

    async def run(self):
        try:
            from aalink import Link
            link = Link(self.bpm)
            link.quantum = 4
            link.enabled = True
        except Exception:
            import traceback
            traceback.print_exc()
            link = None
        task = None
        try:
            while not self.stop.is_set():
                sample = (link.num_peers, link.beat, link.tempo) if link else None
                send = self.tick(time.monotonic(), sample)
                if send:
                    task = asyncio.create_task(asyncio.to_thread(self.deliver, send))
                await asyncio.sleep(.005)
        finally:
            if link:
                link.enabled = False
            if task:
                await task
