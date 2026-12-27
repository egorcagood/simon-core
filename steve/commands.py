"""Bounded local speech commands. No device/network side effects."""
import re

def is_stop_command(text):
 """Accept only stop words with explicitly allowed fillers, never free text."""
 if not isinstance(text,str) or not text or len(text)>100:return False
 command=text.casefold().replace('ё','е')
 # Permit ordinary speech punctuation, but reject quotes, ASR markers and noise.
 if re.fullmatch(r'[а-я\s.,!?:;—–-]+',command) is None:return False
 words=re.sub(r'[.,!?:;—–-]+',' ',command).split()
 if not 1<=len(words)<=6:return False
 stop={'стоп','замолчи','молчи','хватит','остановись'}
 fillers={'ну','да','так','ладно','все','хорошо','пожалуйста','уже','эй'}
 return bool(stop.intersection(words)) and all(word in stop or word in fillers for word in words)

def volume_step(text):
 if not isinstance(text,str):return None
 command=re.sub(r'[^\w]+',' ',text.casefold()).strip()
 if command.startswith('пожалуйста '):command=command[11:].lstrip()
 if command.endswith(' пожалуйста'):command=command[:-11].rstrip()
 up={'громче','погромче','сделай громче','сделай звук громче','звук громче','прибавь громкость','увеличь громкость','прибавь звук'}
 down={'тише','потише','сделай тише','сделай звук тише','звук тише','убавь громкость','уменьши громкость','убавь звук'}
 return 10 if command in up else -10 if command in down else None
