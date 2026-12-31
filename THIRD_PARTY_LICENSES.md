# Third-party licenses

The [MIT License](LICENSE) covers the code of voicetexts only. The programs, libraries
and models it uses keep their own licenses:

| Component | How you get it | License | Copyright |
|-----------|----------------|---------|-----------|
| [pystray](https://github.com/moses-palmer/pystray) | Included in the installer | [LGPL-3.0-or-later](https://www.gnu.org/licenses/lgpl-3.0.html) | 2016-2022 Moses Palmér |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | Included in the installer | [MIT](https://github.com/SYSTRAN/faster-whisper/blob/master/LICENSE) | 2023 SYSTRAN |
| [Whisper](https://github.com/openai/whisper) speech model | Downloaded on the first run | [MIT](https://github.com/openai/whisper/blob/main/LICENSE) | 2022 OpenAI |
| [Ollama](https://github.com/ollama/ollama) | Installed by you | [MIT](https://github.com/ollama/ollama/blob/main/LICENSE) | Ollama |
| [`qwen2.5:3b`](https://ollama.com/library/qwen2.5:3b) | Downloaded by you | [Qwen Research License](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct/blob/main/LICENSE): **non-commercial use only** | Alibaba Cloud |

## pystray

The installer includes pystray as plain files, in `_internal\pystray`, so that you can
replace it with your own version, as the LGPL allows.

## Whisper speech model

The app downloads a converted copy of OpenAI's model from Hugging Face. Both copies are
marked as MIT there:

- with an NVIDIA GPU: `mobiuslabsgmbh/faster-whisper-large-v3-turbo`
- without one: `Systran/faster-whisper-small`. OpenAI's own page for this model,
  `openai/whisper-small`, says Apache-2.0 instead

## qwen2.5:3b

The license allows non-commercial use only, which it defines as "for research or
evaluation purposes only". For commercial use, you must request a license from Alibaba
Cloud, or set `CLEANUP_MODEL` and `COMMAND_MODEL` in `dictate.py` to a model whose
license allows it. Dictation without cleanup and command mode does not use this model.

voicetexts does not include or distribute the model. To read the license that came with
your copy, run `ollama show qwen2.5:3b --license`.

## Other components

The [README](README.md#licenses) lists the other main components. The installer puts the
license text of every included library in the `licenses` folder of the app.
