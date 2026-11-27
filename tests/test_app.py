"""python -m unittest discover -s tests -v   (no Whisper, BERT or Ollama needed)"""
import io
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app
from janvaani.classifier import LiteClassifier
from janvaani.config import Config
from janvaani.enrich import enrich, rule_based

UNSEEN = [
    ("The street light on Main Road has been off for a week", "electricity"),
    ("No water supply in our colony since Monday", "water"),
    ("Big pothole near the school gate", "roads"),
    ("our lane has not been cleaned and the dustbins are overflowing", "sanitation"),
    ("the sewer is blocked and dirty water is coming out of the manhole", "drainage"),
    ("buses on route 12 are always late and the stop has no shed", "transport"),
    ("many children have high fever and there is no doctor at the clinic", "health"),
    ("a man snatched a gold chain from an old woman near the temple", "safety"),
    ("the transformer near my house exploded and we have no power", "electricity"),
    ("pipe burst and clean water is flowing on to the road", "water"),
]


def cfg_in(tmp):
    return Config(data_dir=Path(tmp) / "d", models_dir=Path(tmp) / "m")


class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        body = {"summary": "Street light is off on Main Road.", "priority": "medium", "location": "Main Road",
                "letter": "Respected Sir, the street light is off."}
        out = json.dumps({"message": {"content": json.dumps(body)}}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(out)

    def do_GET(self):
        out = json.dumps({"models": [{"name": "llama3.2:latest"}]}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(out)


class ClassifierTests(unittest.TestCase):
    def test_seed_data_accuracy_on_unseen_sentences(self):
        clf = LiteClassifier.from_csv(Config().seed_csv)
        hits = [clf.predict(t)[0][0] == y for t, y in UNSEEN]
        self.assertGreaterEqual(sum(hits), 9, [t for (t, y), h in zip(UNSEEN, hits) if not h])

    def test_scores_sum_to_one(self):
        clf = LiteClassifier.from_csv(Config().seed_csv)
        self.assertAlmostEqual(sum(s for _, s in clf.predict("garbage everywhere")), 1.0, places=5)


class EnrichTests(unittest.TestCase):
    def test_rules_priority_and_location(self):
        r = rule_based("A live wire fell on the road near Gandhi Park. Please act.", "electricity")
        self.assertEqual(r["priority"], "critical")
        self.assertIn("Gandhi Park", r["location"])
        self.assertIn("Respected", r["letter"])

    def test_falls_back_when_ollama_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = cfg_in(tmp); cfg.ollama_url = "http://127.0.0.1:9"
            _, src = enrich(cfg, "No water in our colony", "water")
            self.assertEqual(src, "rules")

    def test_ollama_used_and_critical_never_downgraded(self):
        srv = HTTPServer(("127.0.0.1", 0), FakeOllama)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                cfg = cfg_in(tmp); cfg.ollama_url = f"http://127.0.0.1:{srv.server_port}"
                f, src = enrich(cfg, "Street light off on Main Road", "electricity")
                self.assertEqual((src, f["priority"], f["location"]), ("ollama", "medium", "Main Road"))
                f, _ = enrich(cfg, "live wire fallen on Main Road", "electricity")
                self.assertEqual(f["priority"], "critical")
        finally:
            srv.shutdown()


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = cfg_in(self.tmp.name); cfg.ollama_url = "http://127.0.0.1:9"
        self.client = create_app(cfg).test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def test_pages_and_health(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        h = self.client.get("/api/health").get_json()
        self.assertTrue(h["classifier"]["ok"])
        self.assertIn("departments", self.client.get("/api/meta").get_json())

    def test_complaint_flow(self):
        r = self.client.post("/api/complaint", json={"text": "The street light on Main Road has been off for a week", "source": "voice"})
        self.assertEqual(r.status_code, 201)
        c = r.get_json()
        self.assertEqual(c["category"], "electricity")
        self.assertEqual(c["status"], "Registered")
        self.assertTrue(c["ref"].startswith("JV-"))
        self.assertIn("Electricity", c["department"])
        self.assertEqual(self.client.patch(f"/api/complaints/{c['id']}", json={"status": "Resolved"}).get_json()["status"], "Resolved")
        self.assertEqual(self.client.patch(f"/api/complaints/{c['id']}", json={"status": "nope"}).status_code, 400)
        self.assertEqual(len(self.client.get("/api/complaints?status=Resolved").get_json()["items"]), 1)
        st = self.client.get("/api/stats").get_json()
        self.assertEqual((st["total"], st["by_category"]["electricity"]), (1, 1))

    def test_validation_and_classify(self):
        self.assertEqual(self.client.post("/api/complaint", json={"text": "hi"}).status_code, 400)
        r = self.client.post("/api/classify", json={"text": "big pothole near the school"}).get_json()
        self.assertEqual(r["scores"][0]["label"], "roads")
        self.assertEqual(self.client.post("/api/classify", json={"text": ""}).get_json()["scores"], [])

    def test_transcribe_with_fake_whisper(self):
        class Fake:
            available = True; error = None
            def transcribe(self, path, lang):
                return {"text": "नल में पानी नहीं आ रहा", "language": "hi", "english": "No water is coming from the tap"}
        with tempfile.TemporaryDirectory() as tmp:
            c = create_app(cfg_in(tmp), stt=Fake()).test_client()
            r = c.post("/api/transcribe", data={"audio": (io.BytesIO(b"x"), "a.webm")}, content_type="multipart/form-data")
            self.assertEqual(r.get_json()["language"], "hi")
            self.assertEqual(c.post("/api/transcribe").status_code, 400)

    def test_transcribe_without_whisper_is_clear(self):
        class No:
            available = False; error = "missing"
        with tempfile.TemporaryDirectory() as tmp:
            c = create_app(cfg_in(tmp), stt=No()).test_client()
            self.assertEqual(c.post("/api/transcribe").status_code, 501)


if __name__ == "__main__":
    unittest.main()
