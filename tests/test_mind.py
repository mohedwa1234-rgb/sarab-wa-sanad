"""Multi-provider mind router tests. Simulated transports only, no real keys."""
import json
import unittest
from datetime import date

from sarab import gemini, groq, mind

NOW = date(2026, 12, 20)
ENV = {'GROQ_API_KEY': 'FIXTURE-GROQ', 'GEMINI_API_KEY': 'FIXTURE-GEMINI',
       'SARAB_GEMINI_FREE_CONFIRMED': 'yes'}


def groq_response(answer):
    return json.dumps({'choices': [{'finish_reason': 'stop',
                                     'message': {'content': json.dumps(answer)}}]}).encode()


def gemini_response(answer):
    return json.dumps({'candidates': [{'finishReason': 'STOP',
                                        'content': {'parts': [{'text': json.dumps(answer)}]}}]}).encode()


class MindRouter(unittest.TestCase):
    def test_story_prefers_groq_worker(self):
        calls = []
        def transport(url, **kw):
            calls.append(url)
            self.assertEqual(kw['headers']['Authorization'], 'Bearer FIXTURE-GROQ')
            return groq_response({'dream': 1})
        out, status = mind.pick('story', {'dream': 3}, {}, ENV, NOW, transport=transport)
        self.assertEqual((out, status), ({'dream': 1}, 'selected:groq'))
        self.assertEqual(calls, [groq.URL])

    def test_critique_prefers_gemini_judge(self):
        calls = []
        def transport(url, **kw):
            calls.append(url)
            return gemini_response({'verdict': 2})
        out, status = mind.pick('critique', {'verdict': 3}, {}, ENV, NOW, transport=transport)
        self.assertEqual((out, status), ({'verdict': 2}, 'selected:gemini'))
        self.assertEqual(calls, [gemini.URLS['critique']])

    def test_quota_failure_falls_back_to_other_provider(self):
        def transport(url, **kw):
            if url == groq.URL:
                raise RuntimeError('429 quota FIXTURE-GROQ')
            return gemini_response({'dream': 0})
        out, status = mind.pick('story', {'dream': 3}, {}, ENV, NOW, transport=transport)
        self.assertEqual((out, status), ({'dream': 0}, 'selected:gemini'))

    def test_missing_groq_key_uses_gemini_only(self):
        env = {k: v for k, v in ENV.items() if k != 'GROQ_API_KEY'}
        out, status = mind.pick('story', {'dream': 3}, {}, env, NOW,
                                transport=lambda url, **kw: gemini_response({'dream': 2}))
        self.assertEqual((out, status), ({'dream': 2}, 'selected:gemini'))

    def test_both_down_fails_closed_without_leaking(self):
        def transport(url, **kw):
            raise RuntimeError('SECRET BODY')
        out, status = mind.pick('critique', {'verdict': 3}, {}, ENV, NOW, transport=transport)
        self.assertEqual((out, status), (None, 'unavailable_or_invalid'))

    def test_groq_rejects_out_of_range_and_bool(self):
        for bad in ({'dream': 99}, {'dream': True}, {'dream': 1, 'extra': 1}):
            out, status = groq.pick('story', {'dream': 3}, {}, ENV, NOW,
                                    transport=lambda url, **kw: groq_response(bad))
            self.assertEqual((out, status), (None, 'unavailable_or_invalid'))


if __name__ == '__main__':
    unittest.main()
