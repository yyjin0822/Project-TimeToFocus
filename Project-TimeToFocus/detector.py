import time

NORMAL, DROWSY, POSTURE, AWAY = "정상", "졸음", "자세불량", "자리비움"


class BaseDetector:
    def detect(self, image):
        raise NotImplementedError


class ManualDetector(BaseDetector):
    def __init__(self):
        self.state = NORMAL

    def detect(self, image):
        return self.state


class StateJudge:
    LIMIT = {DROWSY: 1.5, POSTURE: 2, AWAY: 5}

    def __init__(self):
        self.reset()

    def reset(self):
        self.state = NORMAL
        self.since = time.monotonic()
        self.alerted = False

    def update(self, state):
        now = time.monotonic()
        if state != self.state:
            self.state, self.since, self.alerted = state, now, False
        limit = self.LIMIT.get(state)
        if limit and not self.alerted and now - self.since >= limit:
            self.alerted = True
            return state
        return None
