import unittest

from steve import commands


class StopCommandTests(unittest.TestCase):
 def setUp(self):
  self.assertTrue(callable(getattr(commands,'is_stop_command',None)),
                  'A deterministic stop-command parser is required')

 def test_direct_stop_words_and_explicit_fillers_are_accepted(self):
  for text in ('стоп','замолчи','молчи','хватит','остановись',
               'да стоп','ну стоп','стоп стоп','стоп пожалуйста',
               'ну всё стоп','Эй, СТОП!','Хорошо... остановись, пожалуйста.',
               'ладно так хватит уже','молчи ну пожалуйста',
               'ну да так ладно всё стоп'):
   with self.subTest(text=text):self.assertIs(commands.is_stop_command(text),True)

 def test_negation_questions_and_metalinguistic_phrases_are_rejected(self):
  for text in ('не стоп','не надо молчать','что значит стоп','скажи стоп',
               'стоп это что','я сказал стоп','стоп так стоп молчу',
               'почему молчи','стоп и громче','давайте стоп','стоп затем ответь',
               'ну пожалуйста','хорошо всё',''):
   with self.subTest(text=text):self.assertIs(commands.is_stop_command(text),False)

 def test_quotes_and_recognition_markers_do_not_become_commands(self):
  for text in ('"стоп"',"'стоп'",'«стоп»','“стоп”','‘стоп’',
               '[стоп]','(стоп)','{стоп}','[noise] стоп','стоп (шум)',
               'стоп`','「стоп」','стоп🙂','<стоп>'):
   with self.subTest(text=text):self.assertIs(commands.is_stop_command(text),False)

 def test_substrings_unknown_words_and_non_text_are_rejected(self):
  for text in ('стопка','стопнуть','суперстоп','стоп123','стоп_стоп',
               'stop','стoп','ст оп','стоп/стоп',None,1,b'stop'):
   with self.subTest(text=text):self.assertIs(commands.is_stop_command(text),False)

 def test_limits_apply_to_original_characters_and_normalized_words(self):
  self.assertIs(commands.is_stop_command('стоп'+' '*96),True)
  for text in ('стоп'+' '*97,'стоп '+'ну '*6,'!'*101+'стоп'):
   with self.subTest(text=text):self.assertIs(commands.is_stop_command(text),False)
