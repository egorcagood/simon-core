"""Offline example. Exercise the real dialogue state machine with text fixtures."""
from steve.config import Settings
from steve.core import Audio
from steve.stream import SpeechSession


class Input:
    local_only = True
    text = ""

    def transcribe(self, audio):
        return self.text


class Output:
    text = ""

    def synthesize(self, text):
        self.text = text
        return Audio(bytes(320))


class ScriptedReply:
    def reply(self, question):
        return "Я Саймон, робот в коробке. Сегодня у меня выходной от облака."


def run(lines):
    source, output = Input(), Output()
    session = SpeechSession(
        source, ScriptedReply, output, lambda audio: None,
        local_settings=Settings(home_city="Москва", time_zone="Europe/Moscow"),
        prefix_only=True, require_name=True, followup_seconds=5, post_reply_followup=True,
    )
    session.prompt_question = session.acknowledge_prompt
    session.set_muted(False)
    try:
        for line in lines:
            source.text, output.text = line, ""
            status = session.process(Audio(bytes(320)))
            yield status, output.text
    finally:
        session.disconnect()


if __name__ == "__main__":
    words = ["Саймон", "Который час?", "Стоп", "Продолжай", "Саймон, кто ты?"]
    print("Демо без микрофона и сети. Время настоящее, последняя реплика задана заранее.")
    for line, (status, reply) in zip(words, run(words)):
        print(f"› {line}  [{status}]")
        if reply:
            print(reply)
