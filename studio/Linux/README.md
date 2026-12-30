# Simon Studio · Linux x64 · 0.1.0 Alpha 3

[Скачать для Linux x64 · Download DEB](https://github.com/egorcagood/simon-core/releases/download/studio-v0.1.0-alpha.3/SimonStudio-0.1.0-alpha.3-linux-amd64.deb)

Один файл **SimonStudio-0.1.0-alpha.3-linux-amd64.deb** содержит программу, русскую модель распознавания Vosk и локальную нейросеть Qwen. Для разговора не нужны API-ключ, подписка или VPS.

## Установка без терминала

1. Нужен компьютер Intel или AMD с 64-битной Linux Mint 22, Ubuntu 24.04 или Debian 12/13 и рабочим столом. Освободите около 3 ГБ для загрузки и установки. Закройте предыдущую версию Studio. Удалять её и запускать demo.py не нужно.
2. Откройте файл двойным щелчком. Если открылся архиватор, нажмите правой кнопкой → «Открыть с помощью» → «Программа установки пакетов GDebi» или системный менеджер приложений. Нажмите «Установить» или «Обновить». Для системных компонентов Linux может понадобиться интернет. На чужом компьютере попросите владельца подтвердить установку. Саймон не запрашивает пароли.
3. Откройте **Simon Studio** через меню приложений. Вкладка **Настройка** откроется сама. Можно проверить Qwen или сразу выбрать динамики. Первая загрузка модели занимает время. Если мало свободной памяти, закройте игры.
4. Для Лайт 2 выберите **Яндекс Станция Лайт 2** → **Дальше**. Скажите «Алиса, включи Bluetooth». Если Станция вне Wi-Fi, у Лайт 2 есть [способ с четырьмя короткими нажатиями на кнопку микрофонов](https://alice.yandex.ru/support/ru/station/settings/portable-stations-no-wifi.html). Ничего удерживать не нужно.
5. Нажмите **Bluetooth** и подключите Станцию в окне Linux. Вернитесь в Studio и нажмите **Обновить список**. Если Studio предложила устройство, проверьте название. Выберите Станцию, уменьшите громкость и нажмите **Проверить звук**. Продолжайте, когда услышите голос именно из неё. Если в списке только системный выход, в настройках звука Linux сначала выберите колонку как выход компьютера, затем проверьте «По умолчанию». Для работы без Bluetooth выберите компьютер на первом шаге.
6. Выберите микрофон компьютера или гарнитуры. Нажмите **Проверить** и говорите три секунды. Дальше нажмите **Проверить имя**, дождитесь «Говорите» и скажите один раз «Саймон». Проверка имени длится до семи секунд, команды при этом не выполняются. Если микрофона нет, нажмите **Без микрофона**. Можно печатать вопросы и слышать ответы.
7. Нажмите **Завершить**. В «Диалоге» нажмите **Включить микрофон** и скажите «Саймон, который час?». Попробуйте «Саймон, пора считать деньги». Во время ответа скажите «Стоп» или нажмите Esc. Для нового обращения снова скажите имя.

В этом режиме Станция служит Bluetooth-динамиком. Компьютер должен оставаться включённым, а Studio открытой. Микрофоны Станции не передаются в Studio. Мастер не меняет прошивку, не восстанавливает root и не подключается к чужому серверу. Для работы без колонки достаточно самого компьютера.

## Если Studio уже установлена

При обновлении через менеджер пакетов Linux заменяет предыдущую версию Simon Studio с тем же именем пакета. Ваши настройки по умолчанию сохраняются. Если вы вручную распаковывали файлы проекта в другую папку, они останутся там.

Хотите начать с чистого листа? Откройте **Настройка**, поставьте галочку **Начать заново · удалить прежние настройки Саймона**, нажмите **Сбросить и продолжить** и подтвердите выбор. Перед заменой Studio сохранит прежние команды, характер и звук в локальной папке `~/.config/simon-studio-linux/backups/`. Если галочка серая, прежних настроек в этом профиле нет. Обновление не затрагивает настройки Bluetooth Linux или саму колонку.

**Вернуть настройки** на первом экране загружает последнюю копию перед сбросом. Текущие файлы сначала сохраняются отдельно. Несохранённые правки редактора не попадут в копию. Если старый профиль повреждён, Studio предложит сохранить его и начать заново. Повреждённую копию нельзя применить поверх работающего профиля.

## Если не получилось

Нажмите **Помощь** на любом шаге. Опишите проблему, например «Микрофон есть, но Саймон меня не слышит». Studio проверяет известные ошибки, а для непонятных формулировок просит местную Qwen выбрать подходящую инструкцию. Qwen может ошибиться. Диагнозы берутся только из проверок. Вопрос в этом окне не выполняет компьютерные команды. Если модель не запускается, быстрые подсказки, часы и локальные команды по-прежнему доступны. Для ввода с клавиатуры без голоса есть **Только текст**.

Если вместо колонки звучит компьютер, проверьте подключение и выбор выхода. Если голос сам себя перебивает, убавьте громкость колонки или отодвиньте микрофон. При проблемах с именем попробуйте в тишине сказать отдельно «Саймон», дождаться сигнала и задать вопрос. Команда «Громкость» регулирует системный выход Linux по умолчанию. Он может отличаться от динамика, выбранного в Studio.

## Готовые команды

«Пора считать деньги» открывает установленный калькулятор, «Пора деградировать» открывает YouTube. В редакторе можно выбрать случайную реплику. В «Характер и голос» доступна работа через собственный заранее подготовленный сервер. При запуске связь отключена. Подробнее в [инструкции к мосту](https://github.com/egorcagood/simon-core/blob/main/studio/LINK.md).

## Своя команда

В «Командах» нажмите «Новая команда». Введите фразу без имени, например «запусти игру». Выберите Steam и введите номер установленной игры. Для Counter-Strike 2 это 730. Задайте ответ, отметьте «Команда включена» и сохраните. Скажите «Саймон, запусти игру». Встроенный пример «игра» по умолчанию выключен.

На одну команду приходится одно действие. Можно открыть HTTPS-сайт, передать запуск игры клиенту Steam, выбрать доверенную исполняемую программу без аргументов или установить громкость от 0 до 100 через pactl. Запуск передаётся системе, готовность игры не проверяется. Команду может произнести любой рядом. Не добавляйте опасных действий. Для действий голосом нужно произнести имя вместе с командой либо отдельно перед ней. На вопросы можно отвечать без имени в течение пяти секунд.

Профиль хранится в ~/.config/simon-studio-linux/profile.json. История беседы остаётся в памяти. Микрофон при запуске выключен. Движок модели доступен только на этом компьютере со случайным ключом сеанса. Для беседы платный API и внешний сервер не нужны. Сайты, Steam и ваши программы могут использовать сеть. Удаление приложения доступно через менеджер пакетов, профиль хранится отдельно.

Параметры настройки хранятся отдельно, в setup-v1.json рядом с профилем. Сохраняются выбор входа и выхода, режим, озвучка и отметка о завершении настройки. Автовключения записи нет. Диагностика не сохраняет речь. Для возврата к настройкам откройте вкладку «Настройка». Это неподписанная альфа. Микрофон, акустика, распознавание конкретного голоса и Bluetooth требуют проверки на вашем оборудовании.

## English

This unsigned Linux desktop alpha targets x86-64 Mint 22, Ubuntu 24.04 and Debian 12/13. Open the .deb with your package manager, install dependencies, then launch Simon Studio from the app menu. The interface and speech recognition are Russian. Use the PC microphone and speakers. A Station can be a Bluetooth output. No Station installation, personal server, subscription or API key is required. The first-run wizard includes a speaker test, a microphone meter, a private wake-word check and offline setup help. Choose «Без микрофона» after the output test to type questions and hear replies. Local recognition is opt-in. Try the clock, a free question and Esc to stop. One action per command, with editable aliases, reply and persona. Enable only trusted actions. Nearby people can trigger enabled commands. Hardware validation is pending.

### Upgrading

Close Studio and open the new DEB. The package manager replaces earlier versions of the same package and keeps settings by default. Standalone folders are left alone. To start over, open «Настройка», tick «Начать заново», choose «Сбросить и продолжить» and confirm. The app backs up saved commands, persona and audio settings under `~/.config/simon-studio-linux/backups/` first. Use «Вернуть настройки» to recover the last pre-reset copy. A disabled checkbox means there are no saved settings. The wizard never changes Station firmware.

## Components and build

- [Qwen2.5 1.5B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9) by Qwen Team, Apache 2.0, as qwen.gguf and qwen-license.txt.
- [llama.cpp b13733](https://github.com/ggml-org/llama.cpp/releases/tag/b13733) Ubuntu x64 CPU archive as ubuntu.tgz, MIT. Engine license included.
- [Vosk 0.3.45](https://pypi.org/project/vosk/0.3.45/) manylinux x86-64 wheel as linux.whl, [Russian small 0.22](https://alphacephei.com/vosk/models) as ru.zip and vosk-license.txt, Alpha Cephei, Apache 2.0.
- eSpeak NG, PulseAudio utilities, ALSA, Tk, Python and desktop tools come from the distribution. [Blueman](https://github.com/blueman-project/blueman) and pavucontrol are supported. Pairing is confirmed by the user in Linux.
- Design references include the upstream [Vosk microphone example](https://github.com/alphacep/vosk-api/blob/master/python/example/test_microphone.py), the [llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) and [Yandex Bluetooth troubleshooting](https://alice.yandex.ru/support/ru/station/troubleshooting/no-bluetooth).

For maintainers, use Python 3.11+ from the repository root. Run `PYTHONPATH=. python3 -m unittest discover -s studio/Linux`. On a graphical Linux desktop run `PYTHONPATH=. python3 studio/Linux/test_window.py` and `PYTHONPATH=. python3 studio/Linux/test_guide_ui.py`, followed by `PYTHONPATH=. python3 studio/Linux/test_upgrade_ui.py`. Place the six inputs above in a separate build folder and run `python3 studio/Linux/build.py /path/to/build-folder`. The script checks the exact hashes listed in PINS, packages only selected local classes, code and models, then verifies the payload. It never installs the package.
