import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'skills/ai-year-in-review/scripts/report.py'
SUMMARY = {
    'schema_version': 1,
    'year': 2025,
    'period': {'start': '2025-01-03', 'end': '2025-02-02'},
    'totals': {
        'sessions': 12345, 'subagent_sessions': 14, 'projects': 1,
        'active_days': 11, 'longest_streak': 3,
        'tokens': {'input': 4000, 'cache_read': None, 'cache_write': 0, 'output': 800},
    },
    'agents': [{
        'name': 'Codex', 'sessions': 12345, 'subagent_sessions': 14,
        'tokens': {'input': 4000, 'cache_read': None, 'cache_write': 0, 'output': 800},
        'models': [{'name': 'made-up-model', 'tokens': {
            'input': 4000, 'cache_read': None, 'cache_write': 0, 'output': 800,
        }}],
    }],
    'projects': [{'name': 'My <script>alert(1)</script>', 'sessions': 12345, 'subagent_sessions': 14}],
    'sources': [{'name': 'Example archive', 'status': 'partial'}],
    'cost': {'currency': 'USD', 'estimated_api_value': None, 'priced_tokens': 0,
             'total_tokens': 4800, 'rate_date': '2025-07-14',
             'pricing_sources': ['https://example.com/rates'],
             'actual_spend': {'amount': 19.95, 'currency': 'EUR'}},
}


class ReportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.summary = self.directory / 'summary.json'
        self.summary.write_text(json.dumps(SUMMARY), encoding='utf-8')
        self.output = self.directory / 'out'

    def render(self, *options):
        return subprocess.run(
            [sys.executable, str(SCRIPT), '--summary', str(self.summary),
             '--output-dir', str(self.output), *options],
            check=True, capture_output=True, text=True, timeout=60,
        )

    def test_default_html_is_standalone_localized_and_ready_to_share(self):
        self.render('--format', 'html', '--language', 'nl', '--title', 'Mijn overzicht')
        html = (self.output / 'ai-year-in-review-2025.html').read_text(encoding='utf-8')
        for value in ('lang="nl"', 'Mijn overzicht', '12.345', 'Onbekend', '19,95', 'made-up-model', '2025-07-14'):
            self.assertIn(value, html)
        self.assertIn("default-src 'none'", html)
        for value in ('Projecten', 'alert(1)', 'Logbronnen', 'Example archive', 'Prijsbronnen', 'https://'):
            self.assertNotIn(value, html)

    def test_only_projects_can_be_added_to_a_report(self):
        self.render('--include-projects')
        html = (self.output / 'ai-year-in-review-2025.html').read_text(encoding='utf-8')
        self.assertIn('<dt>Projects</dt><dd>1</dd>', html)
        self.assertIn('My &lt;script&gt;', html)
        for value in ('<script>', 'Log sources', 'Example archive', 'Pricing sources', 'https://'):
            self.assertNotIn(value, html)

    def test_empty_collection_has_no_invented_dates_or_costs(self):
        empty = dict(SUMMARY, period={'start': None, 'end': None}, agents=[], projects=[], sources=[])
        empty['cost'] = dict(SUMMARY['cost'], total_tokens=0, rate_date=None, actual_spend=None)
        self.summary.write_text(json.dumps(empty), encoding='utf-8')
        self.render()
        html = (self.output / 'ai-year-in-review-2025.html').read_text(encoding='utf-8')
        self.assertIn('Unknown', html)
        self.assertIn('No records', html)
        self.assertNotIn('NaN', html)
        self.assertNotIn('None', html)

    def test_custom_labels_and_colors_apply_to_the_report(self):
        labels_path = SCRIPT.with_name('report_labels.json')
        labels = json.loads(labels_path.read_text(encoding='utf-8'))['en']
        labels.update(title='Rapport annuel', sessions='Séances')
        translation = self.directory / 'labels.json'
        translation.write_text(json.dumps({
            'labels': labels, 'thousands_separator': ' ', 'decimal_separator': ',',
        }), encoding='utf-8')
        self.render('--language', 'fr-CA', '--translation', str(translation), '--accent', '#0430bd')
        html = (self.output / 'ai-year-in-review-2025.html').read_text(encoding='utf-8')
        for value in ('lang="fr-CA"', 'Rapport annuel', 'Séances', '12 345', '19,95', '--accent: #0430bd'):
            self.assertIn(value, html)

    def test_money_uses_two_decimal_places(self):
        precise = dict(SUMMARY, cost=dict(SUMMARY['cost'], estimated_api_value=2777.196308605,
                                         actual_spend={'amount': 0.000172, 'currency': 'EUR'}, coverage=None))
        self.summary.write_text(json.dumps(precise), encoding='utf-8')
        self.render()
        html = (self.output / 'ai-year-in-review-2025.html').read_text(encoding='utf-8')
        self.assertIn('2,777.20 USD', html)
        self.assertIn('0.00 EUR', html)
        self.assertIn('Share of recorded tokens with a price</dt><dd>Unknown', html)

    @unittest.skipUnless(os.environ.get('AI_REVIEW_BROWSER_TESTS') == '1', 'requires Playwright Chromium')
    def test_multiple_exports_generate_a_pdf_and_full_size_portrait_cards(self):
        self.render('--format', 'html', '--format', 'pdf', '--format', 'png')
        html = self.output / 'ai-year-in-review-2025.html'
        pdf = self.output / 'ai-year-in-review-2025.pdf'
        self.assertIn('12,345', html.read_text(encoding='utf-8'))
        self.assertEqual(pdf.read_bytes()[:5], b'%PDF-')
        cards = sorted(self.output.glob('*.png'))
        self.assertEqual(len(cards), 3)
        for card in cards:
            self.assertEqual(struct.unpack('>II', card.read_bytes()[16:24]), (2160, 2700))

        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright, playwright.chromium.launch() as browser:
            page = browser.new_page(offline=True, viewport={'width': 360, 'height': 800})
            page.set_content(html.read_text(encoding='utf-8'))
            self.assertEqual(page.locator('h1').inner_text(), 'AI Year in Review')
            self.assertEqual(page.locator('.cover dd').nth(1).inner_text(), '12,345')
            self.assertEqual(page.evaluate('document.documentElement.scrollWidth'), 360)


if __name__ == '__main__':
    unittest.main()
