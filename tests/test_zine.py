from html.parser import HTMLParser
import copy
import importlib.util
import json
from pathlib import Path
import unittest
from unittest import mock
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('zine', ROOT / 'scripts/zine.py')
zine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zine)


class StoryTests(unittest.TestCase):
    def setUp(self):
        self.story = json.loads((ROOT / 'examples/clockwork-orchard.json').read_text())

    def test_fixture_valid_and_render_escapes_untrusted_content(self):
        self.story['title'] = '<script>alert(1)</script>'
        self.story['nodes'][0]['text'] = '<img src=x onerror=alert(1)>'
        self.story['nodes'][0]['choices'][0]['label'] = '<b>Choose</b>'
        output = zine.render(self.story)
        self.assertNotIn('<img src=x', output)
        self.assertNotIn('<script>alert(1)', output)
        self.assertIn('&lt;b&gt;Choose&lt;/b&gt;', output)
        self.assertIn("default-src 'none'", output)

    def test_journey_map_escapes_titles_and_uses_no_extra_passage_ids(self):
        self.story['nodes'][0]['title'] = '\" onclick=\"alert(1)'
        self.story['nodes'][0]['id'] = 'journey-tools'
        self.story['start'] = 'journey-tools'
        for node in self.story['nodes']:
            for choice in node['choices']:
                if choice['target'] == 'gate':
                    choice['target'] = 'journey-tools'
        output = zine.render(self.story)
        self.assertIn('data-title="&quot; onclick=&quot;alert(1)"', output)
        class IdCollector(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids = []
            def handle_starttag(self, tag, attrs):
                self.ids.extend(value for name, value in attrs if name == 'id')
        parser = IdCollector()
        parser.feed(output)
        self.assertEqual(parser.ids.count('journey-tools'), 1)
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        self.assertIn('data-story-progress', output)
        self.assertIn('Previous choice', output)
        self.assertIn('Unexplored passage', output)
        self.assertNotIn('localStorage', output)

    def test_dangling_link_rejected(self):
        self.story['nodes'][0]['choices'][0]['target'] = 'missing'
        with self.assertRaisesRegex(ValueError, 'missing target'):
            zine.validate(self.story)

    def test_duplicate_and_unsafe_ids_rejected(self):
        for bad in ['gate', '</script>']:
            story = copy.deepcopy(self.story)
            story['nodes'][1]['id'] = bad
            with self.assertRaises(ValueError):
                zine.validate(story)

    def test_unreachable_passage_rejected(self):
        self.story['nodes'].append({'id': 'lost', 'title': 'Lost', 'text': 'Lost.', 'choices': []})
        with self.assertRaisesRegex(ValueError, 'reachable'):
            zine.validate(self.story)

    def test_trapped_cycle_rejected(self):
        self.story['nodes'][-1]['choices'] = [{'label': 'Forever', 'target': 'dark'}]
        with self.assertRaisesRegex(ValueError, 'route to an ending'):
            zine.validate(self.story)

    def test_generation_invalid_response_never_retried(self):
        calls = []
        def fake(*args):
            calls.append(args)
            return {'choices': [{'message': {'content': 'not JSON'}}]}
        with self.assertRaises(ValueError):
            zine.generate('test', 'secret', post_fn=fake)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], zine.API)

    def test_generation_parses_valid_response(self):
        def fake(url, body, token):
            self.assertEqual(token, 'secret')
            self.assertEqual(body['model'], zine.MODEL)
            return {'choices': [{'message': {'content': json.dumps(self.story)}}]}
        self.assertEqual(zine.generate('test', 'secret', post_fn=fake)['start'], 'gate')


class PreflightTests(unittest.TestCase):
    def test_existing_output_never_authenticates_or_generates(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'existing.html'
            output.write_text('keep me')
            with mock.patch('sys.argv', ['zine.py', 'story', '--allow-paid-generation', '--output', str(output)]), mock.patch.object(zine, 'device_login') as login, mock.patch.object(zine, 'generate') as generate:
                self.assertEqual(zine.main(), 1)
                login.assert_not_called()
                generate.assert_not_called()
            self.assertEqual(output.read_text(), 'keep me')

    def test_bad_output_suffix_never_authenticates_or_generates(self):
        with mock.patch('sys.argv', ['zine.py', 'story', '--allow-paid-generation', '--output', 'bad.json']), mock.patch.object(zine, 'device_login') as login, mock.patch.object(zine, 'generate') as generate:
            self.assertEqual(zine.main(), 1)
            login.assert_not_called()
            generate.assert_not_called()

    def test_reserved_print_identifier_rejected(self):
        story = json.loads((ROOT / 'examples/clockwork-orchard.json').read_text())
        story['nodes'][0]['id'] = 'print'
        with self.assertRaisesRegex(ValueError, 'Reserved'):
            zine.validate(story)

    def test_network_errors_do_not_echo_request_details(self):
        with mock.patch.object(zine.urllib.request, 'urlopen', side_effect=zine.urllib.error.URLError('SECRET')):
            with self.assertRaisesRegex(RuntimeError, '^Could not reach the service; request was not retried.$'):
                zine.post(zine.API, {}, 'SECRET')


class AuthTests(unittest.TestCase):
    def run_auth(self, responses, expires=120):
        now, waits, calls, messages = [0], [], [], []
        def sleep(seconds):
            now[0] += seconds
            waits.append(seconds)
        responses = iter(responses)
        def post(url, data):
            calls.append((url, data))
            if url.endswith('/code'):
                return {'device_code': 'private-code', 'user_code': 'ABCD', 'verification_uri': 'https://enter.pollinations.ai/device', 'expires_in': expires, 'interval': 5}
            return next(responses)
        result = zine.device_login(post_fn=post, sleep=sleep, clock=lambda: now[0], announce=messages.append)
        return result, waits, calls, messages

    def test_pending_and_slowdown_honour_intervals(self):
        token, waits, calls, messages = self.run_auth([{'error': 'authorization_pending'}, {'error': 'slow_down'}, {'access_token': 'SECRET'}])
        self.assertEqual(token, 'SECRET')
        self.assertEqual(waits, [5, 5, 10])
        self.assertNotIn('SECRET', ''.join(messages))
        self.assertNotIn('private-code', ''.join(messages))
        self.assertEqual(calls[0], (zine.AUTH + 'code', {}))

    def test_denial_stops_polling(self):
        with self.assertRaisesRegex(RuntimeError, 'access_denied'):
            self.run_auth([{'error': 'access_denied'}])

    def test_expiry_stops_polling(self):
        with self.assertRaisesRegex(RuntimeError, 'expired'):
            self.run_auth([{'error': 'authorization_pending'}], expires=10)

    def test_unexpected_authorization_origin_rejected(self):
        def fake(url, data):
            return {'device_code': 'a', 'user_code': 'b', 'verification_uri': 'https://evil.example/', 'expires_in': 30}
        with self.assertRaisesRegex(ValueError, 'origin'):
            zine.device_login(post_fn=fake)


if __name__ == '__main__':
    unittest.main()
