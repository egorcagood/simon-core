# Simon Studio · Windows 10/11 x64 · 0.1.0 alpha 2

[Скачать один EXE / Download Windows installer](https://github.com/egorcagood/simon-core/releases/download/studio-v0.1.0-alpha.2/SimonStudio-0.1.0-alpha.2-win-x64.exe)

[Linux](Linux/README.md) · [Mac](Mac/README.md) · [Свой сервер / Server link](LINK.md)

## Русский

В новом профиле попробуйте «Саймон, пора считать деньги» и «Саймон, пора деградировать». Для случайных шуток поставьте галочку под полем ответа. Если оставите её пустой, Саймон скажет вашу фразу. При обновлении ваши команды сохраняются, новые примеры к ним автоматически не добавляются.

Мне хотелось сказать «Саймон, игра» и запустить контру. В этой версии можно самому задать фразу, выбрать игру и придумать, как Саймон на это ответит.

**Это отдельное Windows-приложение.** Микрофон и звук берутся из Windows. Можно выбрать Станцию как Bluetooth-динамик. Её встроенные микрофоны тут не используются. Программа не подключается к домашнему Саймону, не изменяет прошивку и не требует ключей, Python, Ollama или сервера.

1. Скачайте EXE из выпуска на GitHub. Установщик не подписан. Сверьте SHA256 на странице выпуска. Если нужна среда Visual C++ x64, мастер предложит открыть включённый установщик Microsoft. Ему могут понадобиться права администратора.
2. Откройте «Диалог» и напишите «Сколько будет два плюс два?». Первое обращение загружает Qwen в оперативную память. Для начала закройте тяжёлые игры. Нейросеть может ошибаться.
3. В «Микрофон и голос» выберите русский голос Windows и нажмите «Послушать». Если русского голоса нет, добавьте речевой пакет в параметрах Windows. Кнопка микрофона Станции не выключает микрофон компьютера.
4. В разделе «Команды» выберите «Саймон, игра». Убедитесь, что Counter-Strike 2 установлена в Steam. Нажмите «Проверить» для реального запуска. Затем отметьте «Активна» и сохраните. Для другой игры удалите старое действие, нажмите «+ Steam» и выберите игру из списка. Можно описать игру своими словами. Модель предложит вариант, решение остаётся за вами.
5. Включите микрофон в Studio и скажите «Саймон, игра». Можно сказать «Саймон», дождаться сигнала и произнести команду. Во время ответа скажите «стоп» или нажмите Esc. Уже запущенные игры не закрываются.

**Сценарии.** До восьми вариантов фразы и шести действий по порядку. Приложение запускается из выбранного EXE без дополнительных аргументов, сайт требует HTTPS, громкость задаётся числом 0–100. Любой человек рядом с включённым микрофоном может произнести команду. Не добавляйте чувствительные действия. Запуск передаётся Windows, готовность самой игры не проверяется. Случайная фраза из ответа модели не выполняется как команда.

**Данные.** Профиль хранится в `%LOCALAPPDATA%\SimonStudio\settings.json`. Он содержит фразы и пути владельца. Не публикуйте его. Распознавание и генерация работают на ПК. Движок слушает только внутренний адрес компьютера со случайным ключом на время сеанса. История окна хранится в памяти до закрытия или очистки. «Стоп» сбрасывает контекст диалога. Сайты, Steam и запущенные вами приложения могут использовать интернет.

**Статус альфы.** Сборка и состав EXE проверены на Mac. Модель проверена на Mac с теми же весами. Приёмка интерфейса, драйверов Windows, голоса и реального запуска Steam на ПК ещё нужна. Удаление через «Установленные приложения» позволяет отдельно удалить настройки.

## English

Fresh profiles include Calculator and YouTube commands. Tick the box below the reply to rotate lines. Existing profiles are kept. The optional server link is off at startup.

The self-contained Windows x64 installer includes the local Qwen 2.5 1.5B model, llama.cpp CPU engine, Russian Vosk recognition and the .NET runtime. No paid key, cloud account or Python is needed. The UI and wake phrases are Russian. If necessary, use the included Microsoft Visual C++ x64 installer. Choose an installed Russian Windows voice. This unsigned alpha has been built and checked on macOS, but still needs Windows hardware testing.

Open the conversation tab for text. In the command editor, select the initially disabled Steam example, check the action, enable it and save. Turn on the PC microphone and say “Саймон, игра”. Use “стоп” or Esc to interrupt. This cancels pending actions, without closing programs already launched. Steam, trusted executables, HTTPS sites and volume can be combined. Game recommendations require manual selection. Anyone within earshot can trigger enabled actions.

Audio uses the Windows microphone and output. A Station can serve as a Bluetooth output. There is no Station microphone integration, firmware change or connection to another Simon installation. Settings and paths are local to your Windows account. Keep the settings file private.

## Build

Use .NET SDK 9.0.318. From this directory run:

```sh
dotnet run --project Tests -c Release
dotnet publish App/App.csproj -c Release -r win-x64 --self-contained true -o publish
```

The optional integration test accepts the local llama-server executable and model file as positional arguments. For the release packaging process see [Packaging](Packaging/README.md).
