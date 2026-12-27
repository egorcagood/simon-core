# Simon Studio · Linux x64 · 0.1.0 alpha 2

[Скачать .deb / Download for Linux](https://github.com/egorcagood/simon-core/releases/download/studio-v0.1.0-alpha.2/SimonStudio-0.1.0-alpha.2-linux-amd64.deb)

## Как запустить

1. Нужен обычный компьютер Intel или AMD с 64-битной Linux Mint 22, Ubuntu 24.04 или Debian 12/13 и графическим рабочим столом. Понадобится около 3 ГБ места с учётом загрузки. Если на компьютере мало свободной памяти, перед беседой закройте игры.
2. Скачайте **файл .deb** из раздела Assets. В Linux Mint дважды нажмите на него и выберите «Установить пакет». Если открылся архиватор, нажмите правой кнопкой → «Открыть с помощью» → «Программа установки пакетов GDebi». Менеджер программ может запросить пароль вашего Linux и интернет для системных зависимостей. Если компьютер чужой, попросите владельца установить пакет.
3. В меню приложений найдите **Simon Studio**. Напишите «Который час?» для быстрой проверки. Затем спросите «Сколько будет два плюс два?». Первый свободный вопрос загружает Qwen в память компьютера. Ответы маленькой модели иногда бывают ошибочными.
4. Нажмите «Включить микрофон» и скажите «Саймон, открой Ютуб». Понадобится микрофон компьютера. Станцию можно выбрать в системе как Bluetooth-динамик. Программа не использует микрофоны колонки и не меняет её прошивку.
5. Попробуйте «Саймон, расскажи сказку», затем «стоп» во время ответа и «Саймон, который час?». Клавиша Esc также останавливает речь и сбрасывает диалог. Уже открытые программы продолжат работу. Для проверки с микрофоном лучше использовать наушники.

## Новое в Alpha 2 / New in Alpha 2

«Пора считать деньги» открывает установленный калькулятор, «Пора деградировать» открывает YouTube. В редакторе можно выбрать случайную реплику. Для управления через свой сервер см. [подключение](../LINK.md). Оно выключено при запуске.

The new presets open a supported calculator and YouTube. Enable random replies in the editor. [Optional server link](../LINK.md) starts off.

## Своя команда

В «Командах» нажмите «Новая команда». Введите фразу без имени, например «запусти игру». Выберите Steam и введите номер установленной игры. Для Counter-Strike 2 это 730. Задайте ответ, отметьте «Команда включена» и сохраните. Скажите «Саймон, запусти игру». Встроенный пример «игра» по умолчанию выключен.

На одну команду приходится одно действие. Можно открыть HTTPS-сайт, передать запуск игры клиенту Steam, выбрать доверенную исполняемую программу без аргументов или установить громкость от 0 до 100 через pactl. Запуск передаётся системе, готовность игры не проверяется. Команду может произнести любой рядом. Не добавляйте опасных действий. Для действий голосом нужно произнести имя вместе с командой либо отдельно перед ней. На вопросы можно отвечать без имени в течение пяти секунд.

Профиль хранится в ~/.config/simon-studio-linux/profile.json. История беседы остаётся в памяти. Микрофон при запуске выключен. Движок модели доступен только на этом компьютере со случайным ключом сеанса. Для беседы платный API и внешний сервер не нужны. Сайты, Steam и ваши программы могут использовать сеть. Удаление приложения доступно через менеджер пакетов, профиль хранится отдельно.

Это неподписанная альфа. Установка на реальном ПК, качество микрофона, голосовая остановка и Steam требуют проверки. Если двойной щелчок недоступен, из папки загрузки можно выполнить `sudo apt install ./SimonStudio-0.1.0-alpha.2-linux-amd64.deb`.

## English

This unsigned Linux desktop alpha targets x86-64 Mint 22, Ubuntu 24.04 and Debian 12/13. Open the .deb with your package manager, install dependencies, then launch Simon Studio from the app menu. The interface and speech recognition are Russian. Use the PC microphone and speakers. A Station can be a Bluetooth output. No Station installation, personal server, subscription or API key is required. Local recognition is opt-in. Try the clock, a free question and Esc to stop. One action per command, with editable aliases, reply and persona. Enable only trusted actions. Nearby people can trigger enabled commands. Hardware validation is pending.

## Components and build

- [Qwen2.5 1.5B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9) by Qwen Team, Apache 2.0, as qwen.gguf and qwen-license.txt.
- [llama.cpp b13733](https://github.com/ggml-org/llama.cpp/releases/tag/b13733) Ubuntu x64 CPU archive as ubuntu.tgz, MIT. Engine license included.
- [Vosk 0.3.45](https://pypi.org/project/vosk/0.3.45/) manylinux x86-64 wheel as linux.whl, [Russian small 0.22](https://alphacephei.com/vosk/models) as ru.zip and vosk-license.txt, Alpha Cephei, Apache 2.0.
- eSpeak NG, ALSA, Tk, Python and desktop tools come from the distribution.

For maintainers, use Python 3.11+ from the repository root. Run `PYTHONPATH=. python3 studio/Linux/test_studio.py` and, on a graphical Linux desktop, `PYTHONPATH=. python3 studio/Linux/test_window.py`. Place the six inputs above in a separate build folder and run `python3 studio/Linux/build.py /path/to/build-folder`. The script checks the exact hashes listed in PINS, packages only selected local classes, code and models, then verifies the payload. It never installs the package.
