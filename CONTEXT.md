# Source and release

The [skill](skills/ai-year-in-review/SKILL.md) contains the instructions and scripts. The [marketplace](.claude-plugin/marketplace.json) loads that same folder through the [plugin manifest](.claude-plugin/plugin.json). Build ZIPs from that folder as described in [CONTRIBUTING.md](CONTRIBUTING.md).

1. The scanner reads local session logs and writes a versioned summary with aggregate counts. Run scanner tests with fictional logs only.
2. The skill shows the measured figures and their gaps. The user chooses which files to make.
3. The exporter reads only the summary. HTML, PDF and PNG share the same report data. Claude can also show the report in an Artifact when that feature is available.

Keep logs, personal summaries and reports out of this repository. Use fictional data for [the public example](examples/example-summary.json).

Run the test suite and package checks in [CONTRIBUTING.md](CONTRIBUTING.md) before publishing.
