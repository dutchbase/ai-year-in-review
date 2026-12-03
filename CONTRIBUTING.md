# Contributing

Use Python 3.11 or newer. Keep all runtime files in [the skill folder](skills/ai-year-in-review/SKILL.md) so each agent gets the same code. Add fictional fixtures when you support a new log format. Keep real logs, personal summaries and local paths out of fixtures and issues.

## Run the checks

1. In the repository root, run `python -m unittest discover -s tests -v`. GitHub Actions runs the suite on Windows, macOS and Linux.
2. To exercise browser exports, install Playwright and Chromium as shown in the [README](README.md#export-on-your-computer). Set the `AI_REVIEW_BROWSER_TESTS` environment variable to `1` before running the tests again.
3. If you change a price, give it an effective date and a link to the provider's announcement or pricing page. Test activity on both sides of any price change. Keep unknown prices unknown.
4. If you change the report, regenerate the example from [its fictional summary](examples/example-summary.json). Check it at phone width, in English and Dutch, and with HTML, PDF and PNG selected together.

   ```sh
   python skills/ai-year-in-review/scripts/report.py --summary examples/example-summary.json --output-dir dist --format html --format pdf --format png --title "AI Year in Review · Fictional example"
   ```

   Rename the generated HTML file to `example-report.html` for the release.

## Build and check a release

1. Set the version in [the plugin manifest](.claude-plugin/plugin.json) and update the release links in [the README](README.md). Run `claude plugin validate .` and commit the files.
2. Run the following from the repository root after that commit. The ZIP contains the single skill folder and the license.

   ```sh
   git archive --format=zip --prefix=ai-year-in-review/ --add-file=LICENSE --output=ai-year-in-review.zip HEAD:skills/ai-year-in-review
   python -m zipfile -t ai-year-in-review.zip
   ```

3. Test the marketplace and the Codex installer with clean profiles. Use a fictional summary to check the figures appear before the format choice.
4. Upload the ZIP in Claude and in a ChatGPT workspace with Skills enabled. Run the same check in both. Use the README prompt to test the route without Skills.
5. Attach the ZIP and fictional HTML report to the GitHub release. Check both downloads and the install links.
