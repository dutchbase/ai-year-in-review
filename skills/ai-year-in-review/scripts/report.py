#!/usr/bin/env python3
"""Render an offline HTML report and optional Chromium exports from summary.json."""

import argparse
from decimal import Decimal, InvalidOperation
from html import escape
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


TOKEN_KEYS = ("input", "cache_read", "cache_write", "output")
ACTIVITY_KEYS = ("sessions", "subagent_sessions", "projects", "active_days", "longest_streak")
ASSETS = Path(__file__).parent
ROWS_PER_CARD = 6


def text(value):
    return escape(str(value))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


class Report:
    def __init__(self, summary, language, translation=None, title=None, accent=None):
        self.summary = summary
        self.year = summary["year"]
        self.language = language
        catalogs = read_json(ASSETS / "report_labels.json")
        base_language = language.lower().split("-")[0]
        self.labels = catalogs.get(base_language, catalogs["en"])
        self.separators = (".", ",") if base_language == "nl" else (",", ".")
        self.direction = "ltr"
        if translation is not None:
            self.labels = translation.get("labels", {})
            keys = catalogs["en"].keys()
            if not isinstance(self.labels, dict) or any(
                not isinstance(self.labels.get(key), str) or not self.labels[key].strip() for key in keys
            ):
                raise ValueError("Provide translated text for every key in the English labels.")
            group = translation.get("thousands_separator", self.separators[0])
            decimal = translation.get("decimal_separator", self.separators[1])
            if not all(isinstance(value, str) and len(value) <= 1 for value in (group, decimal)):
                raise ValueError("Number separators must each be one character or empty.")
            self.separators = (group, decimal)
            self.direction = translation.get("direction", "ltr")
            if self.direction not in ("ltr", "rtl"):
                raise ValueError("Direction must be ltr or rtl.")
        elif base_language not in catalogs:
            raise ValueError("Use --translation to provide labels for this language.")
        self.title = text(title or self.labels["title"])
        self.accent = accent

    def label(self, key):
        return text(self.labels[key])

    def display(self, value):
        return self.label("unknown") if value is None else text(value)

    def number(self, value, decimals=0):
        if value is None or isinstance(value, bool):
            return self.label("unknown")
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return self.label("unknown")
        if not number.is_finite():
            return self.label("unknown")
        whole, _, fraction = format(number, f",.{decimals}f").partition(".")
        group, decimal = self.separators
        localized = whole.replace(",", group)
        if fraction:
            localized += decimal + fraction
        return text(localized)

    def money(self, amount, currency):
        if amount is None or not currency:
            return self.label("unknown")
        precision = max(2, min(9, -Decimal(str(amount)).normalize().as_tuple().exponent))
        return f'<bdi>{self.number(amount, precision)} {text(currency)}</bdi>'

    def metrics(self, pairs, css_class="metrics"):
        fields = "".join(
            f'<div><dt>{self.label(key)}</dt><dd>{value}</dd></div>' for key, value in pairs
        )
        return f'<dl class="{css_class}">{fields}</dl>'

    def counters(self, record, keys):
        return [(key, self.number(record.get(key))) for key in keys]

    def cover(self):
        period = self.summary["period"]
        start, end = [self.display(period.get(key)) for key in ("start", "end")]
        dates = start if start == end else f"{start} – {end}"
        return (
            f"<h1>{self.title}</h1>"
            f'<dl class="period"><dt>{self.label("period")}</dt><dd>{dates}</dd></dl>'
            f'{self.metrics(self.counters(self.summary["totals"], ACTIVITY_KEYS))}'
        )

    def breakdown(self):
        tokens = self.summary["totals"]["tokens"]
        cost = self.summary["cost"]
        priced, total = [cost.get(key) for key in ("priced_tokens", "total_tokens")]
        coverage = cost.get("coverage")
        actual = cost.get("actual_spend") or {}
        fields = [
            ("estimated_api_value", self.money(cost.get("estimated_api_value"), cost.get("currency"))),
            ("actual_spend", self.money(actual.get("amount"), actual.get("currency"))),
            ("priced_tokens", f"{self.number(priced)} / {self.number(total)}"),
            ("coverage", self.label("unknown") if coverage is None else f"{self.number(coverage * 100, 1)}%"),
            ("rate_date", self.display(cost.get("rate_date"))),
        ]
        if cost.get("exchange_rate") is not None:
            fields.append(("exchange_rate", self.display(cost["exchange_rate"])))
        return (
            f'<h2>{self.label("usage")}</h2>'
            f"{self.metrics(self.counters(tokens, TOKEN_KEYS))}"
            f'<h3>{self.label("cost")}</h3>{self.metrics(fields)}'
            f'<p class="note">{self.label("estimate_notice")}</p>'
        )

    def usage_row(self, item, model=False):
        name = f'<h3><bdi>{self.display(item.get("name"))}</bdi></h3>'
        activity = [
            pair for pair in self.counters(item, ACTIVITY_KEYS[:2]) if pair[0] in item
        ]
        totals = self.counters(item["tokens"], TOKEN_KEYS) if "tokens" in item else []
        detail = self.metrics(activity + totals, "tags") if activity or totals else ""
        return f'<li class="{"model" if model else "record"}">{name}{detail}</li>'

    def source_row(self, source):
        status = source.get("status")
        status_label = self.label(status) if status in ("found", "partial", "missing", "empty") else self.label("unknown")
        fields = self.counters(source, (key for key in ("files", "recognized_files", "issues") if key in source))
        return (
            f'<li><h3><bdi>{self.display(source.get("name"))}</bdi></h3><p>{status_label}</p>'
            f'{self.metrics(fields, "tags") if fields else ""}</li>'
        )

    def list_cards(self, heading_key, rows, note=None):
        heading = f"<h2>{self.label(heading_key)}</h2>"
        if note:
            heading += f'<p class="note">{self.label(note)}</p>'
        if not rows:
            yield f'{heading}<p class="note">{self.label("none")}</p>'
        for start in range(0, len(rows), ROWS_PER_CARD):
            yield f'{heading}<ul class="list">{"".join(rows[start:start + ROWS_PER_CARD])}</ul>'

    def cards(self):
        yield ("cover", self.cover())
        yield ("breakdown", self.breakdown())
        agents = []
        for agent in self.summary["agents"]:
            agents.append(self.usage_row(agent))
            for model in agent.get("models", []):
                # Include the parent label so models stay clear if a group crosses card boundaries.
                name = self.labels["unknown_model"] if model["name"] == "Unknown model" else model["name"]
                item = dict(model, name=f'{agent["name"]} · {name}')
                agents.append(self.usage_row(item, model=True))
        for card in self.list_cards("agents", agents):
            yield ("", card)
        for card in self.list_cards("projects", [self.usage_row(item) for item in self.summary["projects"]]):
            yield ("", card)
        sources = [self.source_row(source) for source in self.summary["sources"]]
        for card in self.list_cards("sources", sources, note="local_notice"):
            yield ("", card)
        references = []
        for reference in self.summary["cost"].get("pricing_sources", []):
            try:
                url = urlsplit(reference) if isinstance(reference, str) else None
            except ValueError:
                continue
            if url and url.scheme == "https" and url.hostname:
                safe_url = text(reference)
                references.append(f'<li><a href="{safe_url}">{safe_url}</a></li>')
        if references:
            for card in self.list_cards("pricing_sources", references):
                yield ("", card)

    def html(self):
        stylesheet = (ASSETS / "report.css").read_text(encoding="utf-8")
        if self.accent:
            stylesheet += f"\n:root {{ --accent: {self.accent}; }}\n"
        cards = list(self.cards())
        sections = []
        for index, (kind, body) in enumerate(cards, start=1):
            brand = "" if kind == "cover" else f"{self.title} · "
            sections.append(
                f'<section class="card {kind}">'
                f'<header class="card-header"><p class="brand">{brand}{self.year}</p></header>'
                f'<div class="card-content">{body}</div>'
                f'<footer>{index} / {len(cards)}</footer></section>'
            )
        return f'''<!doctype html>
<html lang="{self.language}" dir="{self.direction}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{self.title} · {self.year}</title>
<style>{stylesheet}</style>
</head>
<body><main>
{"".join(sections)}
</main></body>
</html>
'''


def browser_exports(html, destination, stem, formats):
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError as error:
        raise ValueError("Install Playwright for PDF or PNG, or use --format html.") from error

    written = []
    try:
        with TemporaryDirectory(dir=destination) as staging, sync_playwright() as playwright:
            with playwright.chromium.launch() as browser:
                context = browser.new_context(
                    offline=True, viewport={"width": 720, "height": 900}, device_scale_factor=3,
                )
                page = context.new_page()
                page.set_content(html)
                page.evaluate("""() => {
                    document.documentElement.classList.add('export');
                    for (const card of document.querySelectorAll('.card')) {
                        const content = card.querySelector('.card-content');
                        while (card.scrollHeight > card.clientHeight && Number(content.style.zoom || 1) > .3) {
                            content.style.zoom = Number(content.style.zoom || 1) - .05;
                        }
                    }
                }""")
                if "pdf" in formats:
                    name = f"{stem}.pdf"
                    page.pdf(path=str(Path(staging, name)), print_background=True, prefer_css_page_size=True, tagged=True)
                    written.append(name)
                if "png" in formats:
                    for index, card in enumerate(page.locator(".card").all(), start=1):
                        name = f"{stem}-{index:02}.png"
                        card.screenshot(path=str(Path(staging, name)))
                        written.append(name)
                context.close()
            for name in written:
                Path(staging, name).replace(destination / name)
    except PlaywrightError as error:
        raise ValueError(
            "Chromium export failed. Check Playwright with 'python -m playwright install chromium' "
            "or use --format html."
        ) from error
    return [destination / name for name in written]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--format", action="append", choices=("html", "pdf", "png"))
    parser.add_argument("--language", default="en", help="Report language code. Built-in labels: en, nl.")
    parser.add_argument("--translation", type=Path, help="JSON file with custom report labels and number separators.")
    parser.add_argument("--title", help="Optional title from the user's brand.")
    parser.add_argument("--accent", help="Optional brand color in #RRGGBB format.")
    args = parser.parse_args()
    formats = set(args.format or ["html"])
    if not re.fullmatch(r"[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8})*", args.language):
        parser.error("--language must be a language code such as en, nl, or fr-CA.")
    if args.accent is not None and not re.fullmatch(r"#[a-fA-F0-9]{6}", args.accent):
        parser.error("--accent must be a color in #RRGGBB format.")
    try:
        summary = read_json(args.summary)
        if summary.get("schema_version") != 1 or type(summary.get("year")) is not int:
            raise ValueError("Use a summary.json file with schema_version 1 and a year.")
        translation = read_json(args.translation) if args.translation else None
        report = Report(summary, args.language, translation, args.title, args.accent)
        html = report.html()
        stem = f"ai-year-in-review-{report.year}"
        args.output_dir.mkdir(parents=True, exist_ok=True)
        if "html" in formats:
            path = args.output_dir / f"{stem}.html"
            if path.resolve() == args.summary.resolve():
                raise ValueError("Choose an output directory that keeps the summary file separate.")
            path.write_text(html, encoding="utf-8")
            print(path)
        if formats & {"pdf", "png"}:
            for path in browser_exports(html, args.output_dir, stem, formats):
                print(path)
    except (AttributeError, InvalidOperation, OSError, TypeError, ValueError, KeyError) as error:
        parser.exit(1, f"Report failed. {error}\n")


if __name__ == "__main__":
    main()
