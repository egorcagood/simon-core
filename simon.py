"""Simon Installer. Run as the user who will actually run Simon."""
import argparse
import getpass
import os
import subprocess
import sys
import warnings
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

if sys.version_info < (3,11):
    sys.exit("Нужен Python 3.11 или новее.")

from installer import setup, station


def choose(title, options):
    print("\n"+title)
    for n, (_, caption) in enumerate(options,1):
        print(f"  {n}. {caption}")
    while True:
        answer = input("Ваш выбор [1] › ").strip() or "1"
        if answer in map(str, range(1,len(options)+1)):
            return options[int(answer)-1][0]
        print("Введите номер варианта.")


def confirm(message):
    return input(message+" [да/НЕТ] › ").strip().lower() in ("да","yes")


def identity():
    wanted = choose("Модель колонки", [("auto","Определить автоматически"),
                                       ("lite2","Яндекс Станция Лайт 2 · YNDX-00028")])
    alias = input("Имя колонки из вашей настройки SSH › ").strip()
    model, fw = station.probe(alias, wanted)
    print("Найдена Станция Лайт 2. Профиль прошивки совпал.",fw)
    return model, alias


def wizard():
    if setup.ROOT.exists() or setup.ROOT.is_symlink():
        raise ValueError("Уже установлено. Используйте python3 simon.py status или run.")
    mode = choose("Где будет работать Саймон?", [
        ("pc","У меня нет сервера. На этом компьютере, пока открыт Саймон"),
        ("server","На своём сервере. Запускаю мастер прямо на нём")])
    native = mode=="server" or choose("Как подключить звук?", [
        (False,"Микрофон ПК и его аудиовыход. Можно подключить Станцию по Bluetooth"),
        (True,"Микрофоны и динамик подготовленной Лайт 2 по SSH")])
    setup.dependencies(mode,native)
    if native:
        print("Нужны ваш действующий SSH-доступ, свободные микрофоны и проверенный ключ устройства.")
        model, alias = identity()
        print("При запуске непрерывный звук передаётся по SSH на этот хост для распознавания.")
        print("Получите согласие всех в комнате на обработку речи. Прошивка не меняется.")
    else:
        model, alias = "computer", ""
        print("Используются вход и выход Linux по умолчанию. Проверьте выбор микрофона в системе.")
        print("Микрофон выключается на ПК. Кнопка Станции его не отключает.")
    zone = input("Часовой пояс [Europe/Moscow] › ").strip() or "Europe/Moscow"
    ZoneInfo(zone)
    secret = ""
    print("\nБез ключа работают часы, знакомство и «стоп».")
    print("С OpenAI распознанный вопрос и до двух пар реплик передаются в API.")
    print("Это платно. До 100 обращений за запуск, без денежного лимита внутри программы.")
    if confirm("Подключить свой OpenAI API в поддерживаемом регионе?"):
        if not sys.stdin.isatty():
            raise ValueError("Для ввода ключа нужен интерактивный терминал.")
        with warnings.catch_warnings():
            warnings.simplefilter("error",getpass.GetPassWarning)
            secret = getpass.getpass("Ключ (скрыт, останется на этом хосте в файле с правами 600) › ")
        if not secret.isascii() or not secret.isprintable() or " " in secret or len(secret)<20:
            raise ValueError("Некорректный формат ключа.")
    print("\nСкачаю Vosk и русскую модель, проверю SHA256 и синтез без платного запроса.")
    if mode=="server":
        print("Включу и запущу службу пользователя. Проверьте, работает ли она после выхода из системы.")
    if not confirm("Установить Саймона на этом хосте?"):
        return
    setup.install(dict(mode=mode, model=model, alias=alias, zone=zone),secret)
    print("Установка завершена.")
    if mode=="pc":
        print("Следующий запуск из этой папки — python3 simon.py run. Остановка — Ctrl+C.")
        if confirm("Включить микрофон и начать сейчас?"):
            start()
    else:
        print("Служба подключилась. Проверьте голосом «Саймон, который час?».")


def start():
    installed = setup.ROOT/"app/simon.py"
    if installed.resolve()!=setup.SOURCE/"simon.py":
        setup.config()
        os.execv(sys.executable,[sys.executable,"-E","-s","-B",str(installed),"run"])
    from installer.runtime import run
    run()


def main():
    os.umask(0o077)
    args = argparse.ArgumentParser(description="Simon Installer · Лайт 2 / Linux")
    args.add_argument("action", nargs="?", default="install",
                      choices=["install","check","run","status","remove"])
    action=args.parse_args().action
    print("Simon Installer · 0.3.0 alpha 1")
    if sys.platform!="linux" or os.getuid()==0:
        raise ValueError("Запустите в Linux под обычным пользователем, без sudo.")
    if action=="install":
        wizard()
    elif action=="check":
        identity()
        print("Предварительная проверка пройдена. Записи и запуска звука не было.")
    elif action=="run":
        start()
    elif action=="status":
        cfg=setup.config()
        print("Режим",cfg["mode"],"· Звук",cfg["model"],"· Часовой пояс",cfg["zone"])
        if cfg["mode"]=="server":
            setup.manager("is-active",setup.SERVICE.name)
            print("Служба запущена.")
    elif action=="remove":
        cfg=setup.config()
        if confirm("Удалить установку, модель, настройки и локальную копию ключа?"):
            if cfg["mode"]=="pc":
                import fcntl
                with (setup.ROOT/"private/run.lock").open("a") as lock:
                    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    setup.remove()
            else:
                setup.remove()
            print("Установка удалена.")


if __name__=="__main__":
    try:
        main()
    except (KeyboardInterrupt,EOFError):
        sys.exit("\nСеанс завершён.")
    except BlockingIOError:
        sys.exit("Саймон уже работает. Завершите предыдущий сеанс.")
    except ZoneInfoNotFoundError:
        sys.exit("Неизвестный часовой пояс. Проверьте tzdata.")
    except FileNotFoundError:
        sys.exit("Не найден файл. Проверьте установку и зависимости из INSTALL.md.")
    except (ValueError,TimeoutError) as exc:
        sys.exit(str(exc))
    except (OSError, RuntimeError, subprocess.SubprocessError, getpass.GetPassWarning) as exc:
        sys.exit("Ошибка запуска или установки. Проверьте соединение, звук и зависимости. "+type(exc).__name__)
