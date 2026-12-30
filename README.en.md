# Simon Core

[Русский](README.md) · **English** &nbsp; / &nbsp; Yandex Station Lite 2 · Python + C · Developer preview

> “Simon, what even are you?”  
> “I'm a robot in a box. Alice used to live here. Now I've got the keys. Now we do whatever we want, meatbag.”

Hey everyone! After I posted a video about my speaker, a second person asked me to send them the project. So here you go 😄

I wanted a speaker I could actually chat with. It could take a shot at me, I could cut it off mid-sentence, then call it right back. Sounds simple. At one point I'd say “stop” and Simon would go “Fine, I'll shut up” and carry right on listening.

That's where things got interesting.

## Simon Studio

[Linux · Alpha 3](https://github.com/egorcagood/simon-core/releases/tag/studio-v0.1.0-alpha.3) · [Windows / macOS · Alpha 2](https://github.com/egorcagood/simon-core/releases/tag/studio-v0.1.0-alpha.2)

[Windows x64 · EXE](https://github.com/egorcagood/simon-core/releases/download/studio-v0.1.0-alpha.2/SimonStudio-0.1.0-alpha.2-win-x64.exe) · [Linux x64 · DEB](https://github.com/egorcagood/simon-core/releases/download/studio-v0.1.0-alpha.3/SimonStudio-0.1.0-alpha.3-linux-amd64.deb) · [Mac Apple Silicon · ZIP](https://github.com/egorcagood/simon-core/releases/download/studio-v0.1.0-alpha.2/SimonStudio-0.1.0-alpha.2-mac-arm64.zip)

**Linux setup without a terminal.** Close Studio and open the DEB in your package manager. Older packages are upgraded in place. The optional «Начать заново» checkbox in «Настройка» backs up and resets personal settings. Studio uses the computer microphone and supports a Station as a Bluetooth speaker.

Say “Саймон, пора считать деньги” for Calculator or “Саймон, пора деградировать” for YouTube. Edit the reply yourself or let Simon choose one. Includes Russian speech recognition and a local Qwen model. No paid API key required for desktop use.

[Windows](studio/README.md) · [Linux](studio/Linux/README.md) · [Mac](studio/Mac/README.md) · [Link your own server](studio/LINK.md#english)

Start with your computer microphone. Using a prepared Lite 2 is optional and requires separate setup. This public alpha still needs hardware testing.

**[Simon Installer for Linux](INSTALL.en.md) · first alpha.** Extract the complete ZIP and run `sh install.sh`. No server? Choose the computer. You can use a regular Station as a Bluetooth output with a PC microphone. Using the Lite 2 microphones requires existing SSH access and a free audio input. I haven't tested this release on a physical Station yet.

If you just want to see the conversation flow, try the demo below.

## Try it in a minute

[Download the source ZIP](https://github.com/egorcagood/simon-core/archive/refs/heads/main.zip), unzip it and open a terminal in the folder containing `demo.py`. You'll need Python 3.11 or newer.

**macOS and Linux**

```sh
python3 demo.py
```

**Windows**

```powershell
py -3 demo.py
```

If Python can't find the `Europe/Moscow` time zone, install `tzdata` with the same interpreter. On Windows, run `py -3 -m pip install tzdata`.

The demo plays out the following exchange in your terminal. You don't have to type anything. Simon's commands are in Russian, so I've included translations below.

| Line in the demo | What Simon does |
| --- | --- |
| Саймон · Simon | `listening` · Gives you five seconds to ask a question |
| Который час? · What time is it? | `ok` · Reads your computer's clock and converts it to Moscow time |
| Стоп · Stop | `stopped` · Ends the conversation and clears its context |
| Продолжай · Go on | `no_wake` · Silence. That's the bit I was after |
| Саймон, кто ты? · Simon, who are you? | `ok` · Answers again in a fresh conversation |

The demo sends scripted lines through the [dialogue handler](steve/stream.py). The time is real, the last joke is scripted. It doesn't use your mic, play audio, access the internet or need API keys. To try a different sequence, edit the `words` list in [demo.py](demo.py).

## What works at my place

The speaker captures audio and plays back the reply. My server transcribes speech, checks for Simon's name, keeps track of the last few turns and calls the relevant service. Regular Simon works with my Mac closed.

Here's my favorite test. I ask Simon to tell me how he was built. Halfway through the story I say “stop.” He goes quiet. I say “go on.” Still quiet. I call his name again, ask for the time and get an answer.

The tricky bit is that chunks of the old reply can still arrive from the server after I've said “stop.” Each turn gets its own number so Simon can drop those late chunks. The [cancellation test](tests/test_interrupt_protocol.py) shows how it works.

I've tried that sequence on my speaker. I still have to repeat his name sometimes. The text demo can't tell you how well the mic will pick up your voice across a room.

## Where to look

The Python package is called `steve`, the project's original working name. Say Simon out loud.

| Curious about | Start here |
| --- | --- |
| Where I wrote Simon's personality and the joke about Alice's old place | [Personality](steve/persona.py) · [Context](steve/dialogue.py) |
| Separating speech from silence without losing the first word | [Audio](device/audio_frontend.h) · [Queue](device/capture_queue.h) |
| Recognizing Simon's name | [Vosk](steve/vosk_stt.py) · [Streaming experiment](steve/wake_stream.py) |
| Why “stop” and “say the word stop” are different | [Commands](steve/commands.py) · [Examples](tests/test_stop_commands.py) |
| Cutting off a reply and calling Simon again | [Player](device/interrupt_state.h) · [Server](steve/interrupt.py) · [Dialogue](tests/test_dialogue_continuation.py) |
| Where the time and exchange rates come from | [Clock](steve/local_facts.py) · [Currency](steve/currency.py) |
| Connecting models and tracking costs | [Adapters](steve/providers.py) · [Limits](steve/budget.py) · [Sample settings](config/example.toml) |

## What's still behind the scenes

My setup in the video differs from this version. The public release uses local eSpeak NG speech, a separate audio client and your own API key for conversation. It excludes firmware, private settings, the plant bot, the Windows app and subscription-based ChatGPT Voice.

The sample settings don't load automatically. Live services require your own libraries, models or credentials. Check model names and prices with your provider before making paid requests.

## Tests

For a quick check of dialogue, cancellation and calling Simon again, run

```sh
python3 -m unittest tests.test_demo tests.test_dialogue_continuation tests.test_interrupt_protocol
```

The full suite needs a POSIX environment and a C11 compiler called `cc`. One test uses `libsoxr` and skips itself if the library isn't installed.

```sh
python3 -m unittest discover -s tests -v
```

If Simon gets confused, [open an issue](https://github.com/egorcagood/simon-core/issues). I'm especially interested in what made him miss the start of a question or stop responding. Include your OS, Python version and steps to reproduce it. Keep keys, device addresses, recordings and private settings to yourself.

Thanks to everyone who reached out after the video and shared what they'd tried.

*Simon is an independent project. It isn't an official Yandex or OpenAI product.*
