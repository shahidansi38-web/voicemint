import json
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app.agent import SpeechChunks

class StreamTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def events(self, message="We use NAV."):
        result = self.client.post("/api/turn-stream",json={"message":message,"market":"US"})
        self.assertEqual(result.status_code,200)
        return [json.loads(line) for line in result.text.splitlines()]

    def test_sentence_and_flush(self):
        parts=SpeechChunks()
        self.assertEqual(parts.feed("Thanks for sharing."),["Thanks for sharing."])
        self.assertEqual(parts.feed(" When is the upgrade"),[])
        self.assertEqual(parts.finish(),"When is the upgrade")

    def test_long_chunk_bound(self):
        parts=SpeechChunks()
        message="word "*45
        chunks=parts.feed(message)
        self.assertTrue(chunks)
        self.assertTrue(all(len(x)<=100 for x in chunks))
        self.assertEqual(" ".join(chunks+[parts.finish()]),message.strip())

    def test_stream_order(self):
        async def fake(*args):
            yield "Thanks for sharing."
            yield " Are you upgrading next year?"
        with patch("app.main.agent.stream_reply",fake):
            result=self.events()
        self.assertEqual([e["event"] for e in result],["speech","speech","done"])
        self.assertEqual(result[1]["text"],"Are you upgrading next year?")
        self.assertFalse(result[2]["ended"])

    def test_stop_no_provider(self):
        with patch("app.main.agent.stream_reply",side_effect=AssertionError("must not call model")):
            result=self.events("Please do not call me.")
        self.assertTrue(result[-1]["ended"])

    def test_error(self):
        async def fail(*args):
            if False: yield None
            raise RuntimeError("provider failure")
        with patch("app.main.agent.stream_reply",fail):
            result=self.events()
        self.assertEqual(result[-1]["event"],"error")

    def test_stream_guards(self):
        self.assertEqual(self.client.post("/api/turn-stream",json={"message":"hi","market":"ZZ"}).status_code,422)

if __name__ == "__main__":
    unittest.main()
