class ConsoleIO:
    def say(self, text=""):
        print(text)

    def ask(self, key, prompt, ctx=None):
        return input(f"\n? {prompt}\n> ").strip()


class ScriptedIO:
    """Drives the coach from a responder(key, ctx) function and records a readable transcript."""
    def __init__(self, responder):
        self.responder, self.lines = responder, []

    def say(self, text=""):
        self.lines.append(str(text))

    def ask(self, key, prompt, ctx=None):
        ans = str(self.responder(key, ctx or {}))
        self.lines.append(f"\n? COACH ASKS: {prompt}\n> USER: {ans}")
        return ans
