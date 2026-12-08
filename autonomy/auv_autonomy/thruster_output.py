"""Safety gate for /sauvc/thrusters -> Pixhawk. Pure function of its inputs: returns numbers, never sends or arms."""
import math

N = 7
MAX_CMD_AGE = .5


class ThrusterGate:
    def __init__(self, max_age=MAX_CMD_AGE, neutral=1500, span=400, reverse=(False,) * N, trim=(0,) * N):
        self.max_age, self.neutral, self.span = max_age, neutral, span
        self.reverse, self.trim = reverse, trim  # per-channel bench calibration
        self.killed = False
        self.reason = 'killed'

    def reset_kill(self):
        """Explicit operator action; kill never clears itself."""
        self.killed = False

    def output(self, command, command_time, now, *, armed, kill, estimator_valid):
        """command: 7 floats in [-1,1]. Returns 7 zeros unless every condition holds."""
        if kill:
            self.killed = True
        zero = [0.] * N
        if self.killed: self.reason = 'kill'
        elif not armed: self.reason = 'disarmed'
        elif not estimator_valid: self.reason = 'estimator_invalid'
        elif command is None or command_time is None or not math.isfinite(now - command_time) or not 0 <= now - command_time <= self.max_age:
            self.reason = 'stale_command'
        elif len(command) != N or not all(isinstance(v, (int, float)) and math.isfinite(v) and abs(v) <= 1 for v in command):
            self.reason = 'invalid_command'
        else:
            self.reason = ''
            return [float(v) for v in command]
        return zero

    def pwm(self, values):
        """Map [-1,1] -> microseconds (neutral 1500, +-span). Returns a list only."""
        return [round(self.neutral + self.trim[i] + (-v if self.reverse[i] else v) * self.span) if v else self.neutral
                for i, v in enumerate(values)]
