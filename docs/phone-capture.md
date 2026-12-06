# Phone capture and scheduled digests: setup

This sets up the Telegram bot: share a reel, link, screenshot or note from your phone, and it lands in your vault's `inbox/`. It also sets up the morning and weekly digests sent to the same chat. Everything runs on the Mac with launchd (ADR-0014). Nothing here writes wiki pages; you still run `/akasha:ingest` in Claude Code, with a dry run.

## 0. Put `akashactl` on your terminal's PATH (once)

`akashactl` is on Claude's PATH whenever the plugin is loaded, but not on your own terminal's. Add the clone's `bin/` folder to zsh's PATH, then open a new terminal:

```bash
echo 'export PATH="$HOME/code/akasha/bin:$PATH"' >> ~/.zshrc
```

Check it works:

```bash
akashactl --version
```

## 1. Create the bot (phone, 2 min)

1. In Telegram, open **@BotFather** and send `/newbot`. Pick any name, and a username ending in `bot`.
2. BotFather replies with a token like `123456789:AA...`. Treat it like a password: anyone who has it can read what you send the bot.

## 2. Give Akasha the token (Mac)

Paste the token at the prompt, then press Enter and Ctrl-D. It's read from stdin, so it never lands in your shell history.

```bash
akashactl bot token
```

It's stored in `~/.config/akasha/config.json` with mode 600, outside the vault, so a synced vault never carries it.

## 3. Pair your phone

```bash
akashactl bot pair
```

It prints a code. Send `/pair <code>` to your bot from your phone. From then on the bot answers only your chat and ignores everyone else.

## 4. Optional: video and Instagram fetchers

Web pages work out of the box. For YouTube captions and Instagram captions:

```bash
brew install yt-dlp
```

Skip `trafilatura` for now. Akasha's built-in extractor handles normal articles (tested on a live page), and Homebrew's Python refuses `pip install` into itself (PEP 668). A package in a virtual environment wouldn't be visible to `akashactl`, which runs your normal `python3` in isolated mode.

Instagram blocks scripts quickly. Use a **throwaway** Instagram account, never your main one: log in with it in a browser, export its cookies to a Netscape-format file (for example with the "Get cookies.txt LOCALLY" extension), and save the file as `~/.config/akasha/instagram-cookies.txt`. Then add this line to `~/.config/akasha/config.json`:

```json
"instagram_cookies": "/Users/<you>/.config/akasha/instagram-cookies.txt"
```

For reels without a caption, Whisper can transcribe the audio. It's a command-line tool, so install it with pipx, which gives it its own environment and puts `whisper` in `~/.local/bin`. The launchd jobs include that folder. It downloads PyTorch (a few GB) and is slow on 8 GB of RAM, so stick to the `base` model, and skip Whisper entirely if you'd rather send screenshots.

```bash
brew install pipx
```

```bash
pipx ensurepath
```

```bash
pipx install openai-whisper
```

Then add `"whisper_model": "base"` to the config. When a fetch fails anyway (Instagram blocked it, a page needs a login), the bot says so and asks for a screenshot. Send one, and it's saved as an image source.

## 5. Try it by hand first

Run this in the vault folder, then send the bot a link. You should see the reply on your phone.

```bash
akashactl bot run
```

Stop it with Ctrl-C. `akashactl digest morning` and `akashactl digest weekly` print the digests; add `--send` to receive them in Telegram.

## 6. Run it automatically (launchd)

Preview first. This writes nothing:

```bash
akashactl schedule print --vault ~/path/to/vault
```

Then install. The bot then runs whenever you're logged in, the morning digest comes at 07:40, and the weekly one on Sunday at 18:10. Change the times with `--morning HH:MM` and `--weekly "sun HH:MM"`, or leave the bot out with `--no-bot`.

```bash
akashactl schedule install --vault ~/path/to/vault
```

Logs are in `~/Library/Logs/akasha/`. After `claude plugin update akasha@akasha`, run `akashactl schedule install` again, because the plugin's install path changes with each version. To remove everything:

```bash
akashactl schedule uninstall
```

## What the bot does with each message

| You send | Saved as | Then |
| --- | --- | --- |
| A link (with or without a comment) | `.url` file; your comment goes inside it | Captured and fetched right away; your comment is kept with the fetched text |
| A photo or screenshot (with caption) | the image, plus the caption as a note | Captured |
| A file (PDF, etc., up to 20 MB) | the file | Captured |
| Plain text | a note | Captured |
| `/status` | | Replies with the session brief |
| `/digest` | | Replies with this week's digest |

Everything waits in `.raw/` for `/akasha:ingest`.

## Limits to know

- The Mac must be on and awake for the bot and digests. Telegram keeps messages for about 24 hours, and the bot catches up when the Mac wakes.
- If the vault's git history is kept outside a synced folder (ADR-0007), the bot must run on the Mac that holds it.
