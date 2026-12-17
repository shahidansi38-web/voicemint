import unittest
from unittest.mock import patch,MagicMock
from app import cloud_speech
from app.main import app
from fastapi.testclient import TestClient

class CloudTests(unittest.TestCase):
    def test_wav_roundtrip(self):
        wav=cloud_speech.wrap_wav(b"\x00\x00"*24000)
        self.assertEqual(cloud_speech.wav_duration(wav),1)
    def test_reject_bad_wav(self):
        with self.assertRaises(Exception):
            cloud_speech.wav_duration(b"invalid")
    def test_stt_request(self):
        e=cloud_speech.Deepgram("test-key")
        wav=cloud_speech.wrap_wav(b"\x00\x00"*24000)
        with patch("app.cloud_speech.httpx.Client") as client:
            client.return_value.__enter__.return_value.post.return_value.json.return_value={"results":{"channels":[{"alternatives":[{"transcript":"We use NAV."}]}]}}
            self.assertEqual(cloud_speech.transcribe(e,wav),"We use NAV.")
    def test_config_no_key(self):
        with patch("app.cloud_speech.configured",return_value=cloud_speech.Deepgram("private-key")):
            self.assertNotIn("private-key",str(cloud_speech.public_config()))
            self.assertTrue(cloud_speech.public_config()["external_audio"])
    def test_cloud_route(self):
        with patch("app.cloud_speech.configured",return_value=cloud_speech.Deepgram("test")),patch("app.cloud_speech.transcribe",return_value="Test"):
            self.assertEqual(TestClient(app).post("/api/transcribe",content=b"audio").json()["text"],"Test")
    def test_stream_route(self):
        async def chunks(): yield b"\x00\x00"*2400
        async def open_stream(*args): return chunks()
        with patch("app.cloud_speech.configured",return_value=cloud_speech.Deepgram("test")),patch("app.cloud_speech.open_stream",open_stream):
            response=TestClient(app).post("/api/speak-stream",json={"text":"Hello"})
            self.assertEqual(response.status_code,200)
            self.assertEqual(len(response.content),4800)

class CloudRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_transient_stream_retry(self):
        import httpx
        calls=[]
        def handler(request):
            calls.append(request)
            if len(calls)==1:
                return httpx.Response(503)
            return httpx.Response(200,content=b"\x00\x00"*2400)
        actual=httpx.AsyncClient
        transport=httpx.MockTransport(handler)
        with patch("app.cloud_speech.httpx.AsyncClient",side_effect=lambda **kw: actual(transport=transport,**kw)):
            stream=await cloud_speech.open_stream(cloud_speech.Deepgram("test"),"Synthetic test","warm")
            result=b"".join([x async for x in stream])
        self.assertEqual(len(calls),2)
        self.assertEqual(len(result),4800)

    async def test_auth_failure_not_retried(self):
        import httpx
        calls=[]
        def handler(request):
            calls.append(request)
            return httpx.Response(401)
        actual=httpx.AsyncClient
        transport=httpx.MockTransport(handler)
        with patch("app.cloud_speech.httpx.AsyncClient",side_effect=lambda **kw: actual(transport=transport,**kw)):
            with self.assertRaises(httpx.HTTPStatusError):
                await cloud_speech.open_stream(cloud_speech.Deepgram("test"),"Synthetic test","warm")
        self.assertEqual(len(calls),1)
