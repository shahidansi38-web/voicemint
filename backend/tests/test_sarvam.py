import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import sarvam_speech, agent
from app.main import app

class SarvamTests(unittest.TestCase):
    def test_payload(self):
        args=sarvam_speech.args(sarvam_speech.Sarvam("test"),"Hi")
        self.assertEqual(args["json"]["speaker"],"simran_en_customer")
        self.assertEqual(args["json"]["language_code"],"en-IN")
        self.assertEqual(args["json"]["speech_sample_rate"],24000)
    def test_no_secret_in_metadata(self):
        with patch("app.sarvam_speech.configured",return_value=sarvam_speech.Sarvam("secret")):
            self.assertNotIn("secret",str(sarvam_speech.public_config()))
            cfg=TestClient(app).get("/api/config").json()
            self.assertIn("indian",cfg["voices"])
            self.assertIn("Ananya",cfg["market_openings"]["IN"])
    def test_indian_voice_requires_configuration(self):
        with patch("app.sarvam_speech.configured",return_value=None):
            self.assertEqual(TestClient(app).post("/api/speak",json={"voice":"indian","text":"Hello"}).status_code,409)
    def test_indian_stream(self):
        async def stream(): yield b"\x00\x00"*2400
        async def open_stream(*args): return stream()
        with patch("app.sarvam_speech.configured",return_value=sarvam_speech.Sarvam("test")),patch("app.sarvam_speech.open_stream",open_stream):
            r=TestClient(app).post("/api/speak-stream",json={"voice":"indian","text":"Hello"})
            self.assertEqual(r.status_code,200)
            self.assertEqual(len(r.content),4800)
