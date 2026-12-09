"""Step-by-step trace of one answer: what ran, in which order, how long it took (the admin dashboard's Trace tab)."""
import time


class Trace:
    def __init__(self) -> None:
        self.t0 = time.monotonic()
        self.steps: list[dict] = []

    @staticmethod
    def now() -> float:
        return time.monotonic()

    def add(self, step: str, detail: str = "", *, started: float | None = None,
            tokens: tuple[int, int] = (0, 0)) -> None:
        """Record a finished step; `started` is a time from now(), omitted for instant steps (guard checks)."""
        end = time.monotonic()
        start = end if started is None else started
        self.steps.append({"step": step, "start_ms": int((start - self.t0) * 1000), "ms": int((end - start) * 1000),
                           "detail": detail[:400], "tokens_in": tokens[0], "tokens_out": tokens[1]})


def preview(text: str, n: int = 90) -> str:
    """A short, one-line excerpt for the trace."""
    text = " ".join(text.split())
    return repr(text if len(text) <= n else text[:n] + "…")
