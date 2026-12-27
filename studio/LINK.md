# Studio ↔ Simon Installer · Alpha 2

[English](#english) · [Скачать Alpha 2](https://github.com/egorcagood/simon-core/releases/tag/studio-v0.1.0-alpha.2)

## Как это работает

На моём Mac фраза «Саймон, пора считать деньги» открывает Калькулятор. Колонка отвечает «Калькулятор открыт. Думаю, пальцев бы хватило». На домашней сборке я это проверил. Здесь отдельная публичная альфа, её ещё нужно проверить с вашей колонкой.

**Просто попробовать** можно на компьютере. Включите микрофон в Studio, скажите «Саймон, пора деградировать». Должен открыться YouTube. В редакторе можно написать свою реплику или включить случайный ответ. Для этого сервер не нужен.

**Чтобы слушала подготовленная Лайт 2**, нужен ваш Linux с Simon Installer из исходников этой версии. В обычном режиме Bluetooth у Станции работает только вывод звука. Studio не меняет прошивку, не открывает доступ к Станции и не подключается к моему серверу.

1. Скачайте `SimonStudio-0.1.0-alpha.2-source.zip` из этого же релиза. На своём Linux распакуйте его в отдельную папку. Следуйте [инструкции для Simon Installer](../INSTALL.md), вариант 2 или 3. Сначала проверьте «Саймон, который час?» и «стоп» без Studio. В старом архиве Installer 0.3 Alpha 1 моста ещё нет. Если у вас уже есть рабочая установка, сохраните её и используйте отдельную чистую среду для пробы. Мастер не перезаписывает установленную копию.
2. На компьютере со Studio понадобится клиент OpenSSH и уже проверенный вход по ключу в учётную запись, где установлен Simon Installer. В конфигурации OpenSSH задайте имя **simon-studio** для своего сервера. Пример ниже, значения в угловых скобках замените своими. Файл обычно находится в `~/.ssh/config` или `%USERPROFILE%\.ssh\config` на Windows.
3. Проверьте соединение командой ниже. Она должна вывести `OK` без запроса пароля. При ошибке проверьте имя, ключ и отпечаток сервера у его владельца. Оставьте проверку ключа сервера включённой. Секреты и файлы доступа в репозиторий не кладите.
4. В Studio с выключенным микрофоном нажмите кнопку подключения. На Windows она в «Микрофон и голос», на Linux в «Характер и голос», на Mac внизу окна. Оставьте приложение открытым. Подключение включается вручную, один компьютер за раз.
5. Скажите в колонку «Саймон, пора считать деньги», затем отдельно «Саймон, открой Ютуб». Проверьте прерывание ответа словом «стоп» и новый вызов по имени. Уже открытая вкладка или программа останется открытой.

```sshconfig
Host simon-studio
    HostName <your-server>
    User <your-linux-user>
    IdentityFile <path-to-your-key>
    IdentitiesOnly yes
```

```sh
ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes simon-studio "test -r .local/share/simon-installer/app/installer/studio_link.py && echo OK"
```

| Фраза после имени | Действие на компьютере |
| --- | --- |
| Пора считать деньги / Открой калькулятор | Калькулятор |
| Пора деградировать / Открой Ютуб | YouTube |

Подключайте только свой доверенный сервер. Пока есть соединение, он может запрашивать эти действия. Пользователи рядом с микрофоном тоже могут их вызвать. Проверка имени не подтверждает личность. В этом канале передаются код действия, одноразовый номер и результат с выбранной репликой. Свои программы и произвольные сайты остаются локальными. Голосовой сервер отдельно обрабатывает речь согласно вашим настройкам Installer.

Существующие профили сохраняются. Новые примеры автоматически не добавляются в старый список. Если нужной карточки нет, проверьте настройки перед обновлением. На Linux нужен один из поддерживаемых калькуляторов, например GNOME Calculator или KCalc. Нажмите «Отключить» или закройте Studio, чтобы прекратить приём команд.

## English

For local use, switch on the computer microphone in Studio and say “Саймон, пора деградировать” to open YouTube. Edit the reply or enable random lines. The interface and recognition are in Russian.

To use a prepared Lite 2, extract the Alpha 2 source ZIP on a clean Linux host. Follow [Installer options 2 or 3](../INSTALL.en.md). The older Installer release lacks this bridge. Keep existing deployments separate. Confirm the clock and STOP work first. A stock Bluetooth speaker only plays audio.

Use an existing trusted OpenSSH key and the same Linux account as Installer. Add the alias shown above to your OpenSSH config, replacing all placeholders. Verify the host fingerprint independently. The test command should print `OK` without asking for a password. Never share your private key.

Keep the Studio microphone off and connect manually in the Windows audio tab, Linux character tab or the bottom of the Mac window. Leave Studio running. Only one computer can connect at a time. Test the phrases above, interrupt speech with “стоп” and call “Саймон” again. STOP leaves already opened apps running.

Only connect to a server you trust. While linked it can request YouTube or Calculator. Anyone near the listening microphone can trigger enabled actions. This channel carries a fixed action, a one-time ID and the result with your chosen reply. Arbitrary websites, games and executable paths stay local. Installer processes voice separately according to your settings. Existing profiles keep their rules without automatically adding new presets. Disconnect or exit to stop receiving commands.
