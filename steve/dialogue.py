"""Bounded text history validation shared by budget and API transport."""

def validate_history(text,history):
 if type(text) is not str or not text.strip() or len(text)>4000:raise ValueError('input_limit')
 if type(history) is not tuple or len(history)>4 or len(history)%2:raise ValueError('history_limit')
 result=[];total=len(text)
 for i,message in enumerate(history):
  if (type(message) is not dict or set(message)!={'role','content'}
      or message['role']!=('user' if i%2==0 else 'assistant')
      or type(message['content']) is not str or not message['content'].strip()):raise ValueError('history_schema')
  total+=len(message['content'])
  if total>4000:raise ValueError('history_input_limit')
  result.append({'role':message['role'],'content':message['content']})
 return tuple(result)

def history_messages(pairs,text):
 chosen=list(pairs[-2:])
 while chosen:
  history=tuple(m for p in chosen for m in ({'role':'user','content':p['user']},{'role':'assistant','content':p['assistant']}))
  try:return validate_history(text,history)
  except ValueError:chosen.pop(0)
 return validate_history(text,())
