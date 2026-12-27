# Simon Studio · macOS · Alpha 2

[Скачать ZIP для Apple Silicon / Download for Apple Silicon](https://github.com/egorcagood/simon-core/releases/download/studio-v0.1.0-alpha.2/SimonStudio-0.1.0-alpha.2-mac-arm64.zip)

Для Mac с чипом Apple и macOS 15 или новее. Распакуйте ZIP, перенесите Simon Studio в «Программы» и откройте. Для свободного разговора с локальной Qwen нужен Python 3.11+ в стандартном расположении Homebrew, /usr/local/bin или /usr/bin. Модель и распознавание русской речи внутри. Эта тестовая сборка подписана локально, без нотариального заверения Apple. macOS может заблокировать запуск. Оставьте системную защиту включённой.

Для проверки включите микрофон, разрешите к нему доступ и скажите «Саймон, пора считать деньги». Для YouTube скажите «Саймон, пора деградировать». Измените фразу и ответ в карточке. На Mac доступны эти два действия. «Стоп» прерывает ответ. Для [своего сервера](../LINK.md) микрофон компьютера можно оставить выключенным.

## English

Apple Silicon, macOS 15 or newer. Extract the archive, move Simon Studio to Applications and open it. Free-form local chat needs Python 3.11+ in a standard Homebrew, /usr/local/bin or /usr/bin location. The model and Russian speech recognition are included. This ad hoc build is not notarized. macOS may block it. Keep system protection enabled.

Enable the microphone and use the Russian examples above for Calculator and YouTube. Edit a card to change its phrase or reply. Say “стоп” to cancel speech. [Optional server instructions](../LINK.md).

## Build

Use the macOS 26.5 SDK and a clean build directory. Run `python3 -B /path/to/studio/Mac/build.py /path/to/assets`. The script uses the [Linux input set](../Linux/README.md) plus the Apple Silicon llama.cpp b13733 archive as `mac.tgz` and the Vosk macOS library as `libvosk.dylib`. Input hashes are checked in the build scripts. Keep symbolic links when compressing the app. The build runs the protocol and routing checks. Run the bundled executable with `--model` for local inference.
