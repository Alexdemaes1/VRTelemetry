import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

try:
    from fastapi.testclient import TestClient
except (ImportError, RuntimeError):  # TestClient necesita httpx
    TestClient = None

import main


@unittest.skipIf(TestClient is None, "hace falta httpx para probar el servidor")
class JumpscareTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env = patch.dict(os.environ, {"XR_RECORDINGS_DIR": directory.name})
        env.start()
        self.addCleanup(env.stop)
        self.journal = Path(directory.name) / "packets.jsonl"
        main.scare.update(id=0, at=0.0)
        self.client = TestClient(main.app)

    def send(self, ws, seq, events=()):
        ws.send_json({"seq": seq, "t": seq * 50.0, "session_id": "s1", "events": list(events)})
        return ws.receive_json()

    def test_jumpscare_travels_in_the_ack_without_touching_the_recording(self):
        with self.client.websocket_connect("/ws?device_id=T01") as ws:
            self.assertNotIn("scare", self.send(ws, 1))

            response = self.client.post("/api/jumpscare")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"scare": 1, "devices": 1})

            label = {"type": "label", "n": 1, "t": 100.0, "label": "7", "hand": "right"}
            ack = self.send(ws, 2, [label])
            self.assertEqual(ack["scare"], 1)
            self.assertTrue(ack["recorded"])

            # Dos sustos seguidos no: hay que esperar unos segundos.
            self.assertEqual(self.client.post("/api/jumpscare").status_code, 429)
            self.assertEqual(self.send(ws, 3)["scare"], 1)

        recorded = self.journal.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(recorded), 1)
        self.assertIn('"label":"7"', recorded[0])

    def test_pages_and_code_are_revalidated_after_a_deploy(self):
        for path in ("/", "/shitpost", "/static/xr.js", "/static/gallery.js"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertEqual(response.headers["cache-control"], "no-cache", path)
        # Cada versión del código tiene su propia URL: la caché vieja de la Quest no sirve.
        home = self.client.get("/").text
        self.assertIn(f'src="/static/xr.js?v={main.CODE_VERSION}"', home)
        self.assertIn(f'"/static/room.js": "/static/room.js?v={main.CODE_VERSION}"', home)
        self.assertIn(f"/static/gallery.js?v={main.CODE_VERSION}", self.client.get("/shitpost").text)
        dashboard = self.client.get("/dashboard").text
        self.assertIn(f"from '/static/room.js?v={main.CODE_VERSION}'", dashboard)
        self.assertIn('"three": "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.min.js"', dashboard)
        # Las respuestas que ya fijan su propia caché se respetan.
        self.assertEqual(self.client.get("/api/galeria").headers["cache-control"], "no-store")


if __name__ == "__main__":
    unittest.main()
