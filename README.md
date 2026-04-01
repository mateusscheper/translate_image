<p align="center">
  <img src="favicon.png" alt="Translate Screenshot" width="80" />
</p>

<h1 align="center">Translate Screenshot</h1>

<p align="center">
  Capture any area of your screen and get an instant AI-powered translation.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows-blue" alt="Platform" />
  <img src="https://img.shields.io/badge/python-3.10%2B-yellow" alt="Python" />
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License" />
</p>

---

## About

Translate Screenshot is a lightweight Windows tray application that lets you select any region of your screen, send it to an AI vision model, and receive the translated text in seconds. It uses Windows' built-in snipping tool (`Win+Shift+S`) for capture and LangChain + OpenAI for translation.

### Key features

- **Screen capture** — trigger with a configurable hotkey (default `Ctrl+Shift+Print Screen`)
- **AI-powered translation** — uses vision-capable models (e.g. GPT-5-mini) via OpenAI API
- **System tray** — runs quietly in the background with quick access to all features
- **Translation history** — all translations are saved locally with the captured images; open with a dedicated hotkey (default `Ctrl+Alt+Shift+H`)
- **Windows notifications** — get notified when a translation is ready
- **Configurable** — change hotkeys, API key, AI model, provider and startup behavior from the settings window
- **Start with Windows** — optionally launch at login via Windows registry (enabled by default)
- **Multi-language UI** — interface available in 18 languages

### Supported UI languages

| Language | Code |
|---|---|
| Deutsch (German) | `de` |
| English | `en` |
| Español (Spanish) | `es` |
| Français (French) | `fr` |
| हिन्दी (Hindi) | `hi` |
| Bahasa Indonesia | `id` |
| Italiano | `it` |
| 日本語 (Japanese) | `ja` |
| 한국어 (Korean) | `ko` |
| Norsk (Norwegian) | `no` |
| Polski (Polish) | `pl` |
| Português (Brasil) | `pt-br` |
| Português (Portugal) | `pt` |
| Русский (Russian) | `ru` |
| Türkçe (Turkish) | `tr` |
| Українська (Ukrainian) | `uk` |
| Tiếng Việt (Vietnamese) | `vi` |
| 中文 (Chinese) | `zh` |

---

## Requirements

- Windows 10 or later
- Python 3.10+
- An OpenAI API key with access to a vision-capable model

---

## Installation

### From source

```bash
git clone https://github.com/your-username/translate-screenshot.git
cd translate-screenshot
pip install -r requirements.txt
```

### Running directly

```bash
python main.py
```

### Building a standalone executable

```bash
python setup.py --build
```

This installs dependencies and creates a portable `dist/TranslateScreenshot.exe` using PyInstaller.

### Development mode

```bash
python setup.py --dev
```

Kills any running instance, cleans local data (`.config`, `.history`, `.images/`), rebuilds the executable, and launches the app in the background.

---

## Configuration

On first launch, the app will prompt you to:

1. **Select your language** and the target translation language
2. **Enter your API key** and choose the AI model
3. **Walk through a quick tutorial** explaining how the app works

All settings are stored locally in the application directory (`.config` file) and can be changed anytime by right-clicking the tray icon → **Settings**. Logs are stored separately at `%LOCALAPPDATA%/TranslateScreenshot/app.log`.

### Available settings

| Setting | Description |
|---|---|
| Provider | AI provider (currently OpenAI) |
| API Key | Your provider API key |
| Model | AI model name (must support image analysis, default: `gpt-5-mini`) |
| Capture Hotkey | Keyboard shortcut to trigger capture (default: `Ctrl+Shift+Print Screen`) |
| History Hotkey | Keyboard shortcut to open history window (default: `Ctrl+Alt+Shift+H`) |
| Max history | Number of translations to keep (default: `2000`, `-1` = unlimited, `0` = disabled) |
| Start with Windows | Launch the app automatically at login (default: enabled) |

---

## Usage

1. Press the configured hotkey (default `Ctrl+Shift+Print Screen`)
2. Select the screen area you want to translate (Windows Snipping Tool opens)
3. Wait 10–30 seconds for the AI to process the image
4. A Windows notification appears when the translation is ready
5. Left-click the tray icon to view the translation history
6. Right-click the tray icon for capture, settings, or to quit
7. Use `Ctrl+Alt+Shift+H` to quickly open the history window

---

## Project structure

```
translate-screenshot/
├── main.py              # Application entry point
├── setup.py             # Build and dev scripts
├── requirements.txt     # Python dependencies
├── favicon.png          # App icon
├── locales/             # UI translation files (JSON)
│   ├── en.json
│   ├── pt-br.json
│   ├── es.json
│   └── ...
├── .config              # User settings (auto-generated)
├── .history             # Translation history (auto-generated)
├── .images/             # Captured screenshots (auto-generated)
├── .gitignore
└── README.md
```

---

## Adding a new UI language

1. Copy `locales/en.json` to `locales/<lang-code>.json`
2. Translate all string values in the new file
3. Add the language entry to the `LANGUAGES` dictionary in `main.py`

The `lang_name` key in the JSON should contain the language name as displayed to the user.

---

## Contributing

Contributions are welcome! Here's how to get started:

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Make your changes
4. Test locally by running `python main.py`
5. Commit your changes: `git commit -m "Add my feature"`
6. Push to your fork: `git push origin feature/my-feature`
7. Open a Pull Request

### Guidelines

- Keep code simple and readable
- Follow existing code style and patterns
- Update translations if you add or change user-facing strings
- Test on Windows before submitting

---

## Testing

This project currently does not have automated tests. To test manually:

```bash
python main.py
```

1. Verify the tray icon appears
2. Test the hotkey capture and translation flow
3. Check that history saves and displays correctly
4. Verify settings changes persist after restart

If you'd like to contribute automated tests, that would be a great first contribution!

---

## Logs

Logs are stored at:

```
%LOCALAPPDATA%/TranslateScreenshot/app.log
```

Access them from the tray icon → **Settings** → **View Logs**.

---

## License

This project is licensed under the [MIT License](LICENSE).

---

## Acknowledgments

- [LangChain](https://github.com/langchain-ai/langchain) — AI framework for the translation pipeline
- [OpenAI](https://openai.com/) — Vision-capable language models
- [pystray](https://github.com/moses-palmer/pystray) — System tray integration
- [Pillow](https://python-pillow.org/) — Image processing
- [winotify](https://github.com/versa-syahptr/winotify) — Windows toast notifications
- [keyboard](https://github.com/boppreh/keyboard) — Global hotkey support