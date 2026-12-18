"""Offline tests; no provider network, real serial connection, or database writes."""
import unittest
from unittest.mock import patch
from agents import scientific_reasoning as r


class ScientificReasoningTests(unittest.TestCase):
    def setUp(self):
        # Test fixtures are evidence strings, not sensor readings or training captures.
        self.rows = [dict(source='paper', chunk_id='p1-c1', title='Test reference', page=1,
                          category='geology', text='Water pressure can affect slope stability.'),
                     dict(source='paper', chunk_id='p1-c2', title='Test reference', page=1,
                          category='geology', text='Another overlapping passage.'),
                     dict(source='case', chunk_id=0, title='Test historical reference', page=None,
                          category='historical', text='Antecedent wetness was investigated in this case.')]

    def fake_retrieve(self, query, top_k=12, category=None):
        return [x for x in self.rows if category is None or x['category'] == category]

    def good_call(self, prompt, payload):
        if 'claims' in payload:
            return {'approved': list(payload['claims'])}
        e = payload['evidence'][0]
        return {'claim': {'source_id': e['id'], 'quote': e['text'],
                          'interpretation': 'This provides research context only.'}}

    def test_page_dedup(self):
        with patch.object(r, 'retrieve', self.fake_retrieve):
            self.assertEqual(len(r.evidence_for('test', 'geology')), 1)

    def test_valid_claim(self):
        with patch.object(r, 'retrieve', self.fake_retrieve):
            result = r.research('water pressure', call=self.good_call, enabled=True)
            self.assertEqual(result['llm_status'], 'ok')
            self.assertEqual(result['verification_status'], 'reviewed')
            self.assertIn('paper#p1-c1', result['llm_explanation'])

    def test_unknown_citation_and_invented_quote(self):
        rows = r.packet(self.rows)
        self.assertIsNone(r.validate_claim({'source_id': 'fake', 'quote': self.rows[0]['text'], 'interpretation': 'This is a test.'}, rows))
        self.assertIsNone(r.validate_claim({'source_id': rows[0]['id'], 'quote': 'This quote is invented.', 'interpretation': 'This is a test.'}, rows))

    def test_unconfigured_fallback(self):
        with patch.object(r, 'retrieve', self.fake_retrieve):
            result = r.research('water pressure', call=lambda *a: self.fail('Provider must not be called'), enabled=False)
            self.assertEqual(result['llm_status'], 'not_configured')
            self.assertIsNone(result['llm_explanation'])
            self.assertTrue(result['sources'])

    def test_provider_failure(self):
        def fail(*args): raise TimeoutError('test only')
        with patch.object(r, 'retrieve', self.fake_retrieve):
            result = r.research('water pressure', call=fail, enabled=True)
            self.assertIsNone(result['llm_explanation'])
            self.assertTrue(result['sources'])

    def test_reviewer_rejection(self):
        def reject(prompt, payload):
            if 'claims' in payload: return {'approved': []}
            return self.good_call(prompt, payload)
        with patch.object(r, 'retrieve', self.fake_retrieve):
            result = r.research('water pressure', call=reject, enabled=True)
            self.assertIsNone(result['llm_explanation'])
            self.assertTrue(all(x['claim'] is None for x in result['agent_results'].values()))

    def test_role_routing(self):
        self.assertEqual(r.select_roles({}), ['geology','historical'])
        self.assertEqual(r.select_roles({'moisture_pct':80}), ['hydrology','historical'])
        self.assertEqual(r.select_roles({'tilt_deg':4}), ['movement','historical'])


if __name__ == '__main__': unittest.main()
