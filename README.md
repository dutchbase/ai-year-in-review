# AI Year in Review

See how you used Claude Code and Codex over a calendar year. Review the numbers, then turn them into a report you can keep or share.

## Install and start

| Where you use it | What to do |
| --- | --- |
| **Claude Code 2.1.275 or later** | Paste `/plugin install ai-year-in-review --marketplace dutchbase/ai-year-in-review` into Claude Code and confirm. Start with `/ai-year-in-review:ai-year-in-review`. |
| **Earlier Claude Code** | Run `/plugin marketplace add dutchbase/ai-year-in-review`, then `/plugin install ai-year-in-review@ai-year-in-review`. Start with `/ai-year-in-review:ai-year-in-review`. |
| **Codex** | Paste `$skill-installer https://github.com/dutchbase/ai-year-in-review/tree/v0.1.1/skills/ai-year-in-review` into Codex. Start a new session and run `$ai-year-in-review`. |
| **Claude in the browser** | Download the [skill ZIP](https://github.com/dutchbase/ai-year-in-review/releases/download/v0.1.1/ai-year-in-review.zip). In Claude, go to **Plugins → Add → Upload plugin**. This dialog also accepts skills. If your sidebar still says Customize, go to **Customize → Skills → + → Upload a skill**. Enable code execution in **Settings → Capabilities** if needed. Ask “Make my AI year in review.” |
| **ChatGPT with Skills** | Download the [skill ZIP](https://github.com/dutchbase/ai-year-in-review/releases/download/v0.1.1/ai-year-in-review.zip). Go to **Plugins → Skills → Add → Upload from your computer**. Ask “Make my AI year in review.” Your plan and workspace settings control access. |
| **ChatGPT without Skills** | Use [the copyable prompt below](#use-chatgpt-without-skills). |
| **Other agents** | With a recent GitHub CLI, run `gh skill install dutchbase/ai-year-in-review ai-year-in-review --agent AGENT --scope user`. Replace `AGENT` with your agent's name from the [supported list](https://cli.github.com/manual/gh_skill_install). For a manual install, extract the [skill ZIP](https://github.com/dutchbase/ai-year-in-review/releases/download/v0.1.1/ai-year-in-review.zip) and copy the `ai-year-in-review` folder into your agent's skills directory. |

[Claude Code plugin instructions](https://code.claude.com/docs/en/plugins/install#add-a-marketplace-and-install-in-one-command) · [Codex skill installer](https://github.com/openai/codex/tree/main/codex-rs/skills/src/assets/samples/skill-installer) · [Claude Plugins page](https://support.claude.com/en/articles/17740565-manage-plugins-skills-and-connectors-from-one-plugins-page) · [Claude custom skills](https://support.claude.com/en/articles/12512198-how-to-create-custom-skills) · [Skills in ChatGPT](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

## What each agent can do

| Where you use it | Collect usage | Make a report |
| --- | --- | --- |
| Claude Code, Codex or a compatible agent on your computer | Runs the local scanner with Python 3.11 or newer. | HTML. Add Playwright with Chromium for PDF and PNG. |
| Claude in the browser | Upload the summary you made and reviewed on your computer. | HTML or a Claude Artifact. Use local export for PDF or PNG if the browser session lacks the tools. |
| ChatGPT or another hosted agent | Upload the summary you made and reviewed on your computer. | HTML. Use local export for PDF or PNG if the session lacks the tools. |

Try the [fictional HTML report](https://github.com/dutchbase/ai-year-in-review/releases/download/v0.1.1/example-report.html) or inspect its [example summary](examples/example-summary.json).

## Collect on your computer

Your local agent can do this for you. To collect the numbers yourself, follow these steps.

1. Install [Python](https://www.python.org/downloads/) 3.11 or newer on Windows, macOS or Linux.
2. Download and extract the [skill ZIP](https://github.com/dutchbase/ai-year-in-review/releases/download/v0.1.1/ai-year-in-review.zip).
3. Open a terminal in the extracted `ai-year-in-review` folder.
4. Run this command to create `summary.json` in that folder. Use `py -3` on Windows or `python3` on macOS and Linux if your terminal cannot find `python`.

   ```sh
   python scripts/year_in_review.py collect --output summary.json
   ```

5. Open `summary.json` in a text editor. Review it before uploading it to a hosted agent or sharing it.

The scanner uses the current calendar year and your computer's time zone. Add `--year 2025` to choose another year. Quote a folder path if it contains spaces. Repeat a folder option to add more than one folder.

| Option | What it does |
| --- | --- |
| `--project-root PATH` | Check an additional project folder for logs. |
| `--log-root PATH` | Search an additional folder of session logs and archives. |
| `--only-project PATH` | Count sessions whose working folder is inside the chosen project folder. |
| `--include-project-names` | Include project folder names. Leave this off before sharing if you want anonymous labels. |
| `--billing PATH` | Include your actual spending as a separate figure. Supply a JSON file such as `{"amount": 59.99, "currency": "EUR"}` covering the same period and scope. The estimate stays in USD. |

## Export on your computer

1. In the terminal, stay in the extracted `ai-year-in-review` folder.
2. For PDF or PNG, install Playwright and its Chromium browser.

   ```sh
   python -m pip install playwright
   python -m playwright install chromium
   ```

3. Run this command to put the report files in the `output` folder. For another export, replace `output` with a new folder name. Keep the `--format` options for the files you want. HTML by itself needs only Python.

   ```sh
   python scripts/report.py --summary summary.json --output-dir output --format html --format pdf --format png
   ```

4. Open the HTML file in your browser or the PDF in your PDF reader. The PNG files are 2160 × 2700 pixels each.

The report uses English by default. Add `--language nl` for Dutch. Set a custom title with `--title "My AI Year"` or a brand color with `--accent "#285A4C"`. The local exporter uses the same figures in every format. HTML opens without an internet connection.

Reports leave out log sources and pricing sources. Add `--include-projects` if you want project counts and a breakdown. Money amounts appear with two decimal places. Use the PNG cards for social media.

## Use ChatGPT without Skills

1. Make and review your `summary.json` on your computer.
2. Upload that file to a new chat.
3. Paste this prompt.

> Make my AI year in review from the attached summary.json. Use the language I write in, or English if unclear. First show the measured dates, session counts, streak, token use by agent and model, and price coverage. Treat null as unknown. Use only the measured figures. Label the API estimate as API value and show actual spending separately if supplied. Display money amounts with exactly two decimal places. Leave out log and pricing sources. Then ask which files I want. Offer standalone offline HTML, PDF and 2160 × 2700 PNG cards and let me pick several. Suggest PNG for social media. Leave out project counts, entries and names from all files unless I explicitly ask for projects. Use the same figures and units in all formats. If PDF or PNG is unavailable, give me the HTML and the local export steps at https://github.com/dutchbase/ai-year-in-review#export-on-your-computer.

## Privacy and coverage

The scanner opens session logs read-only and runs offline. It writes aggregate counts to your chosen output. The summary omits prompts, answers, full paths, keys and device names. By default it uses labels such as “Project 1.” Dates and usage patterns are still personal. Review your summary and report before sharing them.

The report describes the logs available to the scanner. Logs can expire, be deleted or live on another device. Sessions with no project can still count. Usage totals cover the token counters present in the logs. Input, cache reads and cache writes are separate counts. The price table uses standard published API rates and shows how much measured usage it could price. The API value is a comparison figure. Your bill may include subscriptions, credits, taxes or other charges.

## Troubleshooting

- **My agent cannot find the skill.** Start a fresh session. In Claude Code, use the full name `/ai-year-in-review:ai-year-in-review`.
- **Coverage is missing or partial.** Check that you ran the scanner on the computer that contains the logs. If needed, supply their location with `--log-root`. A partial result can include usable entries from a damaged file.
- **An archive is unreadable.** Python can read gzip archives directly. For Zstandard archives (`.zst`), use Python 3.14 or install `zstd` and make it available in your terminal.
- **A token count or API value is unknown.** The log may omit the counter, the model may be unknown, or the rate table may lack a price for the activity date.
- **PDF or PNG cannot find Chromium.** Run the Playwright install step with the same Python you use to run the report. On Linux, if system libraries are missing, see [Playwright's browser setup](https://playwright.dev/python/docs/browsers).
- **Skills is missing from ChatGPT.** Use the [prompt and summary route](#use-chatgpt-without-skills). [ChatGPT Skills availability](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

## Update or remove

| How you installed | Update | Remove |
| --- | --- | --- |
| Claude Code plugin | In Claude Code, run `/plugin marketplace update ai-year-in-review` and update the plugin in `/plugin`. Restart Claude Code. | Run `/plugin uninstall ai-year-in-review@ai-year-in-review`. If you want to remove its catalog too, run `/plugin marketplace remove ai-year-in-review`. |
| Codex skill installer | Move the old `ai-year-in-review` folder outside `$CODEX_HOME/skills`. Run the installer with the new release URL and start a new session. | Delete the `ai-year-in-review` folder inside `$CODEX_HOME/skills` (normally `~/.codex/skills`) and start a new session. |
| Claude browser upload | In **Plugins → Your plugins** (or **Customize → Skills**), replace the old upload with the new ZIP. | Remove the skill from the same list. |
| ChatGPT upload | In **Plugins → Skills**, replace the old upload with the new ZIP. | Use the skill's menu in **Plugins → Skills** to disable or delete it. |
| GitHub CLI | Run `gh skill update ai-year-in-review`. | Run `gh skill list` to find the installed copy. Delete its `ai-year-in-review` folder. |
| Manual ZIP | Replace the folder with the one from the new ZIP. | Delete the installed folder. |

[MIT license](LICENSE) · [Contributor guide](CONTRIBUTING.md)
