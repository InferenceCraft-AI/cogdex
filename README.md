# Cogdex

*Index your mind. Offline.*

Cogdex is a Mac app that answers questions about your personal records: passports,
visas, insurance cards, bills, leases and tax forms. It reads the files you give it, and
the AI model runs on your own Mac.

![Cogdex answering two questions about a passport and naming the file each answer came from](docs/images/chat-window.png)

**[Download for Mac](https://cogdex.app/install.html)** · Apple silicon, macOS 12 or later, 8 GB of memory

The same Mac app is on the [GitHub Releases](https://github.com/InferenceCraft-AI/cogdex/releases) page. The install page is the usual place to get it.

Cogdex is in beta and is not yet notarized by Apple, so macOS asks you to allow it once.
The install page shows how.

## What it does

- **Answers with sources.** Each answer from your documents names the file it came from.
  Open it beside the answer to check.
- **Reads scans and photos.** Apple Vision OCR runs on your Mac.
- **Checks passport numbers.** It decodes the machine-readable zone and verifies the
  check digits instead of trusting raw OCR.
- **Calculates dates in code.** Ages and expiry dates are not left to the model.
- **Warns you before documents expire** with a macOS notification.
- **Remembers facts** you tell it, such as a blood type or a preferred name.

![Adding a lease to the Cogdex folder, asking about the rent, and opening the source text](docs/images/demo.webp)

*The people and documents shown are fictional.*

Supported files: PDF (including filled-in forms and scans), Word, Excel, CSV, PowerPoint,
saved emails, web pages, RTF, OpenDocument, text, Markdown, and images including HEIC.

If a file cannot be read, Cogdex says so and lists it under **Documents**,
in **Couldn’t read**. That includes a PDF that needs a password, a damaged file, a
file with no readable text, and types it cannot open yet, such as Pages or older Excel files. A
password-locked PDF stays unread until you add an unlocked copy.

## Privacy

Your documents, questions and answers stay on your Mac. There is no account and no
cloud AI service.

The Mac app has its own AI engine. If you also use Ollama, Cogdex leaves yours alone.

Cogdex uses the internet to download the AI engine and models during setup, and to
check for updates when you ask it to.

Its database is not encrypted by Cogdex. Turn on FileVault to protect it on disk.

## Run from source

You need a Mac, [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/).

```bash
brew install uv ollama
git clone https://github.com/InferenceCraft-AI/cogdex.git
cd cogdex
uv sync
```

Start Ollama and leave it running in its own terminal:

```bash
ollama serve
```

Download the two models, about 2.3 GB in total:

```bash
ollama pull qwen3.5:2b-q4_K_M
ollama pull embeddinggemma-2:270m
```

Then index a file and ask about it:

```bash
uv run cogdex ingest ~/Documents/notes.md
uv run cogdex chat
```

For the browser app, run `uv run cogdex serve` and open the URL it prints.

## Documentation

| Guide | Covers |
| --- | --- |
| [Using Cogdex](docs/usage.md) | Indexing, chat, facts, folder sync, browser app |
| [How it works](docs/how-it-works.md) | Answers, sources, passports, dates |
| [Configuration](docs/configuration.md) | Settings and changing models |
| [HTTP API](docs/api.md) | Endpoints and examples |
| [Database](docs/database.md) | Viewing your data, schema |
| [Troubleshooting](docs/troubleshooting.md) | Common errors and fixes |
| [Development](docs/development.md) | Tests, desktop app, project layout |
| [Releasing](docs/releasing.md) | Building and shipping the Mac app |
| [Design](docs/design.md) | Architecture |

## Known limitations

- Answers can be wrong. Check the original document before relying on one.
- Poor scans can produce garbled text.
- Only passport-style machine-readable zones are decoded, not ID cards.
- Answers appear all at once rather than streaming.
- A PDF that needs a password is not read. Add an unlocked copy instead.
- Excel, Pages, Numbers, and Keynote files are not read yet.
- A file with no readable text is listed as not read, rather than indexed empty.

## License

[Apache License 2.0](LICENSE). The license covers the source code. It does not grant the
right to ship a modified build under the Cogdex name or logo.
