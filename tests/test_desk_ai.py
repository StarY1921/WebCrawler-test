"""隔离验证单次资料问答：不加载现有密钥，不调用外部模型。"""
import unittest
from unittest.mock import Mock, patch

import requests

from crawler.desk_ai import _DirectSession, make_request, run_request
from crawler.discovery import sample


class SingleRecordAiTest(unittest.TestCase):
    def setUp(self):
        self.row = sample("news").rows[0]
        self.request = make_request("cloud", "https://api.example.org/v1", "demo", "demo-only-key",
                                    question="讲什么", record=self.row)

    def test_disabled_invalid_targets_and_empty_model(self):
        for profile, url, model in (
            ("off", "http://localhost:11434/v1", "m"),
            ("local", "https://api.example.org", "m"),
            ("cloud", "http://api.example.org", "m"),
            ("cloud", "https://localhost", "m"),
            ("cloud", "https://127.0.0.1", "m"),
            ("cloud", "https://api.example.org?test=yes", "m"),
            ("cloud", "https://api.example.org", ""),
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                make_request(profile, url, model, "example", test=True)
        with self.assertRaises(ValueError):
            make_request("cloud", "https://api.example.org/v1", "test", test=True)

    def test_cloud_consent_and_minimal_scope(self):
        req = self.request
        self.assertNotIn(req.key, req.confirm_text)
        self.assertNotIn(req.key, repr(req))
        factory = Mock()
        with self.assertRaises(ValueError):
            run_request(req, session_factory=factory)
        factory.assert_not_called()
        session = factory.return_value
        response = session.post.return_value
        response.status_code = 200
        response.json.return_value = {"choices": [{"message": {"content": "解释。"}}]}
        result = run_request(req, approved=True, session_factory=factory)
        session.post.assert_called_once()
        args, kwargs = session.post.call_args
        self.assertEqual(args, (req.destination,))
        self.assertIn(self.row.title, str(kwargs["json"]))
        self.assertNotIn(self.row.link, str(kwargs["json"]))
        self.assertNotIn(sample("news").rows[1].title, str(kwargs["json"]))
        self.assertIn(self.row.link, result)
        self.assertNotIn(req.key, result)

    def test_connectivity_with_no_document_or_key(self):
        req = make_request("local", "http://localhost:11434/v1", "local", test=True, record=self.row)
        self.assertEqual(req.endpoint, "http://127.0.0.1:11434/v1")
        self.assertNotIn(self.row.title, req.text)
        with _DirectSession() as s, patch("requests.Session.post") as post:
            self.assertFalse(s.trust_env)
            response = post.return_value
            response.status_code = 200
            response.json.return_value = {"choices": [{"message":{"content":"OK"}}]}
            self.assertIn("没有发送资料", run_request(req, session_factory=lambda: s))
            self.assertNotIn("Authorization", post.call_args.kwargs["headers"])
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            self.assertGreaterEqual(post.call_args.kwargs["json"]["max_tokens"], 256)

    def test_errors_redacted_and_once(self):
        req = self.request
        with patch("requests.Session.post") as post:
            post.return_value.status_code = 401
            post.return_value.text = req.key
            with self.assertRaisesRegex(ValueError, "认证失败") as err:
                run_request(req, approved=True)
            self.assertNotIn(req.key, str(err.exception))
            post.assert_called_once()
            post.reset_mock()
            post.side_effect = requests.Timeout()
            with self.assertRaisesRegex(ValueError, "超时"):
                run_request(req, approved=True)
            post.assert_called_once()
