import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import providers

CONFIG = {"providers":[{"name":"gemini","model":"gemini-3.5-flash-lite","key":"test-key"},
                       {"name":"openrouter","model":"openrouter/free","key":"other-test-key"}]}

class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_fallback_before_output(self):
        async def fake(p, messages):
            if p.name=="gemini":
                raise TimeoutError()
            yield "Hello"
        with patch("app.providers.stream_one",fake):
            output=[x async for x in providers.stream_routed([],providers.from_config(CONFIG))]
        self.assertEqual(output,["Hello"])

    async def test_incomplete_reply_never_spoken(self):
        called=[]
        async def fake(p,messages):
            called.append(p.name)
            if p.name=="gemini":
                yield "Partial"
                raise RuntimeError("failure")
            yield "Complete question?"
        with patch("app.providers.stream_one",fake):
            output=[x async for x in providers.stream_routed([],providers.from_config(CONFIG))]
        self.assertEqual(output,["Complete question?"])
        self.assertEqual(called,["gemini","openrouter"])

    async def test_deadline_cancels_slow_primary(self):
        async def fake(p,messages):
            if p.name=="gemini":
                await asyncio.sleep(1)
                yield "Too late"
            else:
                yield "Fallback question?"
        with patch("app.providers.stream_one",fake),patch("app.providers.response_budget",return_value=0.02):
            output=[x async for x in providers.stream_routed([],providers.from_config(CONFIG))]
        self.assertEqual(output,["Fallback question?"])

    async def test_partial_timeout_is_discarded(self):
        async def fake(p,messages):
            if p.name=="gemini":
                yield "Partial"
                await asyncio.sleep(1)
            else:
                yield "Fallback response."
        with patch("app.providers.stream_one",fake),patch("app.providers.response_budget",return_value=0.02):
            output=[x async for x in providers.stream_routed([],providers.from_config(CONFIG))]
        self.assertEqual(output,["Fallback response."])

    async def test_primary(self):
        called=[]
        async def fake(p,messages):
            called.append(p.name)
            yield "Success"
        with patch("app.providers.stream_one",fake):
            output=[x async for x in providers.stream_routed([],providers.from_config(CONFIG))]
        self.assertEqual(output,["Success"])
        self.assertEqual(called,["gemini"])

    def test_free_model_guard(self):
        with self.assertRaises(ValueError):
            providers.from_config({"providers":[CONFIG["providers"][0],
                {"name":"openrouter","model":"openai/gpt-4o","key":"test"}]})

    def test_private_metadata(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"provider.json"
            path.write_text(json.dumps(CONFIG))
            with patch.dict(os.environ,{"VOICE_PROVIDER_CONFIG":str(path)}):
                result=providers.public_config()
                self.assertEqual([p["name"] for p in result],["gemini","openrouter"])
                self.assertNotIn("test-key",str(result))

    def test_openai_primary_route(self):
        data={"providers":[{"name":"openai","model":"gpt-4o-mini","key":"test-openai"},*CONFIG["providers"]]}
        routes=providers.from_config(data)
        self.assertEqual([p.name for p in routes],["openai","gemini","openrouter"])
        self.assertEqual(routes[0].base_url,"https://api.openai.com/v1")
        self.assertNotIn("test-openai",repr(routes))

    def test_unapproved_paid_model_rejected(self):
        with self.assertRaises(ValueError):
            providers.from_config({"providers":[{"name":"openai","model":"gpt-4o","key":"test"}]})

    async def test_openai_first_then_gemini(self):
        routes=providers.from_config({"providers":[{"name":"openai","model":"gpt-4o-mini","key":"test-openai"},*CONFIG["providers"]]})
        called=[]
        async def fake(p,messages):
            called.append(p.name)
            if p.name=="openai": raise TimeoutError()
            yield "What is your current ERP?"
        with patch("app.providers.stream_one",fake):
            self.assertEqual([x async for x in providers.stream_routed([],routes)],["What is your current ERP?"])
        self.assertEqual(called,["openai","gemini"])
