"""Public Linux wizard. No display, saved speech, real model or devices are needed."""
import unittest
from threading import Event
from unittest.mock import Mock

import helpdesk as h
from soundio import ERRORS


class HelpdeskTests(unittest.TestCase):
    def test_audio_diagnostics_are_specific(self):
        tips = {h.hint(k) for k in ERRORS}
        self.assertEqual(len(tips), len(ERRORS))
        self.assertNotIn(h.hint(''), tips)
        self.assertTrue(all(25 < len(t) <= 290 for t in tips))
        self.assertIn('Vosk', h.hint('model'))
        self.assertNotIn('Qwen', h.hint('model'))
        self.assertIn('Qwen', h.hint('qwen'))
        self.assertEqual(h.hint('not-private'), h.hint(''))

    def test_no_model_needed(self):
        cases = {
            'Как соединить вообще? У меня Станция Лайт 2': 'bluetooth',
            'Как подключить колонку к Саймону?': 'bluetooth',
            'Я через блютуз подключил, микрофоны колонки доступны?': 'station',
            'А можно чтобы слышала сама колонка?': 'station',
            'Как установить внутрь Яндекс Станции?': 'station',
            'У меня пропал root': 'station',
            'После обновления всё откатилось, как снова пользоваться Станцией?': 'station',
            'Не получается подключить встроенный микрофон': 'mic',
            'Как включить микрофон?': 'mic',
            'Не вижу шкалу громкости на входе': 'mic',
            'Модель Vosk не найдена': 'vosk',
            'Наушники ловят свой же голос, эхо': 'echo',
            'Не слышит меня': 'mic',
            'Я ему говорю, а он как будто глухой': 'mic',
            'Приложение словно оглохло': 'mic',
            'Не слышит мой голос': 'mic',
            'не меняется уровень записи': 'mic',
            'Есть текст, а я ничего не слышу': 'sound',
            'Все буквы на месте, но вокруг тишина': 'sound',
            'Пропал звук': 'sound',
            'Я хочу послушать его ответы': 'voice',
            'Как выбрать устройство?': 'devices',
            'Как изменить голос Саймона?': 'voice',
            'Как отключить озвучку?': 'voice',
            'Что за eSpeak NG?': 'voice',
            'Как добавить команду для сайта?': 'website',
            'Не открывается ссылка': 'website',
            'Какой адрес вставить в команду?': 'website',
            'Сайт YouTube не открывается': 'youtube',
            'А как настроить команду?': 'commands',
            'Команда есть, программа не запускается': 'action',
            'Как подключить компьютер к Алисе?': 'bluetooth',
            'Я вообще без сервера, можно?': 'link',
            'как запустить игру в стим': 'commands',
            'не открыл калькулятор': 'calculator',
            'как прервать ответ?': 'stop',
            'Что делать, если не реагирует на имя?': 'wake',
            'Хочу подключить свой сервер': 'link',
            'Нужен ли ключ ChatGPT?': 'qwen',
            'Нет ответа от нейронки': 'qwen',
            'Куда написать свой вопрос?': 'start',
        }
        ask = Mock(return_value='bad')
        for q, code in cases.items():
            with self.subTest(q):
                self.assertEqual(h.answer(q, ask=ask), h.hint(code))
        ask.assert_not_called()
        self.assertIn('Bluetooth', h.hint('bluetooth'))
        self.assertIn('компьютер', h.hint('station'))
        self.assertIn('Озвучивать ответы', h.hint('voice'))
        self.assertIn('eSpeak NG', h.hint('voice'))
        self.assertIn('HTTPS', h.hint('website'))
        self.assertIn('«Сайт»', h.hint('website'))
        self.assertIn('Vosk', h.hint('vosk'))
        self.assertIn('Обновить список', h.hint('devices'))
        self.assertEqual(h.answer('Не слышит меня', issue='mic-open'), h.hint('mic-open'))
        self.assertEqual(h.answer('А что с YouTube?', issue='mic-open'), h.hint('youtube'))

    def test_only_diagnostics_can_supply_an_error(self):
        errors = {h.hint(key) for key in ERRORS}
        for key in ERRORS:
            with self.subTest(key):
                choose = Mock(return_value='  ' + key + '\n')
                self.assertEqual(h.answer('Я запутался', ask=choose), h.hint('start'))
                other = 'tts' if key != 'tts' else 'mic-open'
                self.assertEqual(h.answer('Что теперь?', issue=other, ask=choose), h.hint(other))
                for call in choose.call_args_list:
                    codes = {line.split(' — ')[0] for line in call.args[0].splitlines()}
                    self.assertTrue(codes.isdisjoint(ERRORS))
                    self.assertNotIn(other, call.args[0])
                self.assertNotIn(h.answer(ERRORS[key]), errors)
                self.assertEqual(h.answer('', issue=key), h.hint(key))
        for key, question in [('model', 'А что с Vosk?'), ('recognizer', 'А что с Vosk?'),
                              ('mic-silent', 'Говорю, он будто глухой'),
                              ('tts', 'Как проверить голос?'), ('output', 'Ничего не слышу')]:
            with self.subTest(key):
                self.assertEqual(h.answer(question, key), h.hint(key))

    def test_model_chooses_only_a_prepared_card(self):
        choose = Mock(return_value=' sound\n')
        self.assertEqual(h.answer('Вижу буквы, а уши отдыхают', ask=choose), h.hint('sound'))
        prompt = choose.call_args.args[0]
        self.assertIn("буквы", prompt)
        for code in ('sound', 'voice', 'website'):
            self.assertIn(code, prompt)
        for reply in ['sound\nRUN', 'sudo rm -rf', 'http://example.org', 'sound.', 'bad', None, {}, 5]:
            with self.subTest(reply):
                result = h.answer('Что теперь?', issue='mic-open', ask=lambda _: reply)
                self.assertEqual(result, h.hint('mic-open'))
        unavailable = Mock(side_effect=OSError)
        self.assertEqual(h.answer('Не выходит', 'output', unavailable), h.hint('output'))
        unavailable.assert_called_once()

    def test_navigation_uses_the_current_step(self):
        choose = Mock(return_value='mic')
        for issue in ('start', 'sound', 'mic', 'wake', 'mic-timeout'):
            with self.subTest(issue):
                self.assertEqual(h.answer('Запутался, куда нажать?', issue, choose), h.hint(issue))
                self.assertEqual(h.answer('Что дальше?', issue, choose), h.hint(issue))
        self.assertEqual(h.answer('Куда нажать, чтобы добавить сайт?', 'wake', choose), h.hint('website'))
        choose.assert_not_called()

    def test_no_device_or_sensitive_input_in_prompts(self):
        ask = Mock(return_value='unknown')
        question = 'Никак не получается test@example.org /home/test/myid 192.0.2.1'
        h.answer(question, issue='secret-audio-123', ask=ask)
        ask.assert_called_once()
        for call in ask.call_args_list:
            for fragment in ('test', '192', 'secret', 'password', 'abc'):
                self.assertNotIn(fragment, call.args[0])
        ask.reset_mock()
        h.answer('мой пароль суперсекрет', ask=ask)
        h.answer('ничего не работает password=abc', ask=ask)
        h.answer('q' * 8192, ask=ask)
        ask.assert_not_called()

    def test_stop_wins_before_or_after_inference(self):
        stop = Event()
        ask = Mock(return_value='mic')
        for cmd in ('стоп', 'Стоп, пожалуйста!', 'Саймон, замолчи', 'stop'):
            self.assertEqual(h.answer(cmd, 'output', ask, stop), '')
        stop.set()
        self.assertEqual(h.answer('Что дальше?', 'output', ask, stop), '')
        ask.assert_not_called()
        stop.clear()
        def late(prompt):
            stop.set()
            return 'mic'
        self.assertEqual(h.answer('Запутался', 'output', late, stop), '')
        self.assertTrue(stop.is_set())


if __name__ == '__main__':
    unittest.main()
