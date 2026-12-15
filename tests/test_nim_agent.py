"""The NIM benchmark adapter, against a local stand-in server. No test leaves this machine."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "nim_agent.py"
KEY = "not-a-real-key-for-tests"


def chat(content, finish="stop"):
    return 200, {}, {"choices": [{"message": {"content": content}, "finish_reason": finish}]}


class NimAgentTests(unittest.TestCase):
    def setUp(self):
        self.seen = []
        self.reply = lambda request: chat("READY")
        test = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.seen.append((self.path, self.headers.get("Authorization"), body))
                status, headers, payload = test.reply(body)
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/v1"

    def run_script(self, *args, prompt="hello", key=KEY, url=None):
        env = {k: v for k, v in os.environ.items() if k not in {"NVIDIA_API_KEY", "NIM_BASE_URL"}}
        env.update(NIM_BASE_URL=url or self.url, no_proxy="127.0.0.1")
        if key:
            env["NVIDIA_API_KEY"] = key
        return subprocess.run([sys.executable, str(SCRIPT), *args], input=prompt, env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)

    def test_the_prompt_goes_out_and_only_the_answer_comes_back(self):
        self.reply = lambda request: chat("<think>Friday? No.</think>\nDeploy on Tuesday — café.")
        result = self.run_script("--model", "maker/model", prompt="when do we deploy?")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "Deploy on Tuesday — café."),
                         result.stderr)
        path, authorization, body = self.seen[0]
        self.assertEqual((path, authorization), ("/v1/chat/completions", f"Bearer {KEY}"))
        self.assertEqual(body["model"], "maker/model")
        self.assertEqual(body["messages"], [{"role": "user", "content": "when do we deploy?"}])

    def test_a_rate_limit_is_waited_out(self):
        replies = [(429, {"Retry-After": "0"}, {"detail": "slow down"}), chat("done")]
        self.reply = lambda request: replies.pop(0)
        result = self.run_script("--model", "m")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "done"), result.stderr)
        self.assertEqual(len(self.seen), 2)

    def test_a_refused_key_fails_once_and_is_not_printed(self):
        self.reply = lambda request: (401, {}, {"detail": f"bad key {KEY}"})
        result = self.run_script("--model", "m")
        self.assertEqual((result.returncode, result.stdout, len(self.seen)), (1, "", 1))
        self.assertIn("HTTP 401", result.stderr)
        self.assertNotIn(KEY, result.stderr)

    def test_a_redirect_does_not_take_the_key_with_it(self):
        self.reply = lambda request: (302, {"Location": self.url + "/elsewhere"}, {})
        self.assertEqual(self.run_script("--model", "m").returncode, 1)
        self.assertEqual(len(self.seen), 1)

    def test_a_cut_off_or_empty_answer_says_so_instead_of_passing_as_one(self):
        for reply, why in ((chat("Deploy on", "length"), "cut off"), (chat("<think>hm</think>"), "finish_reason stop"),
                           (chat("", "tool_calls"), "reply has nothing")):
            with self.subTest(why=why):
                self.reply = lambda request, reply=reply: reply
                result = self.run_script("--model", "m")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(result.stdout.startswith("(no answer:"), result.stdout)
                self.assertIn(why, result.stdout)
                self.assertNotIn("Deploy on", result.stdout)

    def test_a_reply_that_is_not_a_chat_completion_is_a_failure(self):
        self.reply = lambda request: (200, {}, {"error": "x"})
        result = self.run_script("--model", "m")
        self.assertEqual((result.returncode, result.stdout), (1, ""))

    def test_one_blank_answer_is_a_miss_and_the_run_goes_on(self):
        self.reply = lambda request: chat("" if "Which branch" in request["messages"][0]["content"] else "READY")
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "results.json"
            result = self.run_script("--ab", "--yes", "--model", "m", "--out", str(out))
            report = json.loads(out.read_text(encoding="utf-8"))["results"][0]
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(report["rows"]), 12)
        self.assertIn("branch-policy without Link, branch-policy with Link", result.stdout)

    def test_an_empty_answer_is_asked_again(self):
        replies = [chat(""), chat(None), chat("done")]
        self.reply = lambda request: replies.pop(0)
        result = self.run_script("--model", "m")
        self.assertEqual((result.returncode, result.stdout.strip(), len(self.seen)), (0, "done", 3), result.stderr)

    def test_the_key_never_goes_over_plain_http_to_another_machine(self):
        result = self.run_script("--model", "m", url="http://nim.example.test/v1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("https", result.stderr)

    def test_the_ab_needs_yes_and_a_key(self):
        result = self.run_script("--ab")
        self.assertEqual(result.returncode, 2)
        self.assertIn("75 calls", result.stderr)
        self.assertEqual(self.run_script("--ab", "--yes", key="").returncode, 2)
        self.assertEqual(self.seen, [])

    def test_the_ab_scores_each_model_and_keeps_going_past_one_that_fails(self):
        def reply(request):
            if request["model"] == "gone":
                return 404, {}, {"detail": "no such model"}
            return chat("READY")

        self.reply = reply
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "results.json"
            result = self.run_script("--ab", "--yes", "--model", "gone", "--model", "here", "--out", str(out))
            saved = out.read_text(encoding="utf-8")
        self.assertEqual(result.returncode, 1, result.stderr)
        gone, here = json.loads(saved)["results"]
        self.assertIn("HTTP 404", gone["not_scored"])
        self.assertNotIn("not_scored", here, here.get("not_scored"))
        self.assertEqual((here["agent"], here["scenarios"], len(here["rows"])), ("here", 12, 12))
        calls = [body["model"] for _, _, body in self.seen]
        self.assertEqual((calls.count("gone"), calls.count("here")), (1, 25))
        for private in (KEY, str(ROOT)):
            self.assertNotIn(private, saved + result.stdout)


if __name__ == "__main__":
    unittest.main()
