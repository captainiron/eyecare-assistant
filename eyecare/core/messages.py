"""Warm, calm, time-of-day aware Chinese reminder copy."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
import random
from typing import Callable


@dataclass(frozen=True)
class WarmMessage:
    """Short warm title for the compact pill, subtitle on hover, and completion note."""

    title: str
    subtitle: str
    complete_text: str


_MORNING_MESSAGES: tuple[WarmMessage, ...] = (
    WarmMessage(
        title="晨光正好，向窗外远眺一会儿吧",
        subtitle="望向 6 米外的远景，顺便轻轻眨眨眼",
        complete_text="远眺完成，开启清亮的一天",
    ),
    WarmMessage(
        title="新的一天，先给眼睛透透气",
        subtitle="把视线从屏幕移向远处，放松睫状肌",
        complete_text="眼睛歇好啦，继续好状态",
    ),
    WarmMessage(
        title="上午专注很棒，抬头望望远方",
        subtitle="柔和远眺 {break_sec} 秒，视力更轻松",
        complete_text="远眺完成，双眼亮晶晶",
    ),
)

_MIDDAY_MESSAGES: tuple[WarmMessage, ...] = (
    WarmMessage(
        title="午间小憩前，先看看远处吧",
        subtitle="移开视线望向最远的建筑或绿意",
        complete_text="远眺完成，眼睛松了一口气",
    ),
    WarmMessage(
        title="盯屏 {interval} 分钟啦，让眼睛散个步",
        subtitle="轻轻眨眼两三次，远眺放松焦点",
        complete_text="双眼休息好啦，继续加油",
    ),
)

_AFTERNOON_MESSAGES: tuple[WarmMessage, ...] = (
    WarmMessage(
        title="午后辛苦啦，抬头看看远方吧",
        subtitle="望向窗外 6 米外，给双眼放个小假",
        complete_text="远眺完成，午后依然清澈",
    ),
    WarmMessage(
        title="给专注的眼睛，留 {break_sec} 秒温柔",
        subtitle="视线移向远处绿意或天空，放松肩颈",
        complete_text="眼睛歇好啦，保持这份从容",
    ),
    WarmMessage(
        title="专注 {interval} 分钟啦，向远处眺望一下",
        subtitle="让紧绷的睫状肌慢慢舒展开来",
        complete_text="远眺完成，眼睛轻盈多啦",
    ),
)

_EVENING_MESSAGES: tuple[WarmMessage, ...] = (
    WarmMessage(
        title="傍晚微风温柔，向远处看看吧",
        subtitle="把目光投向窗外远方，缓和眼部疲劳",
        complete_text="远眺完成，傍晚也要善待自己",
    ),
    WarmMessage(
        title="忙碌一天啦，先让双眼歇一歇",
        subtitle="轻轻眨眼并望向远处，放松眼周肌肉",
        complete_text="眼睛歇好啦，辛苦了",
    ),
)

_LATE_NIGHT_MESSAGES: tuple[WarmMessage, ...] = (
    WarmMessage(
        title="夜深了，抬头望望远处歇一歇",
        subtitle="夜间屏幕更易眼干，多眨眨眼再继续",
        complete_text="远眺完成，早点休息哦",
    ),
    WarmMessage(
        title="晚安之前，先给眼睛一点温柔",
        subtitle="移开目光看向房间远处，舒缓酸胀感",
        complete_text="眼睛放松好啦，注意劳逸结合",
    ),
)

_GENERAL_MESSAGES: tuple[WarmMessage, ...] = (
    WarmMessage(
        title="专注 {interval} 分钟啦，看看远方吧",
        subtitle="望向 6 米外远景 {break_sec} 秒，无需操作自动完成",
        complete_text="远眺完成，眼睛歇好啦",
    ),
    WarmMessage(
        title="让视线离开屏幕，去远处喘口气",
        subtitle="轻轻眨眨眼，把焦距放远一点",
        complete_text="远眺完成，继续舒适工作吧",
    ),
    WarmMessage(
        title="眼睛有点累啦，抬头远眺一会儿",
        subtitle="放松眉心与双眼，{break_sec} 秒后自动收起",
        complete_text="双眼恢复活力啦",
    ),
)


def time_slot_for_hour(hour: int) -> str:
    """Map local 24-hour clock hour to a warm time-of-day slot."""
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 14:
        return "midday"
    if 14 <= hour < 18:
        return "afternoon"
    if 18 <= hour < 22:
        return "evening"
    return "late_night"


class MessagePicker:
    """Select warm contextual messages without repeating recent picks."""

    def __init__(
        self,
        now_fn: Callable[[], datetime] | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._now_fn = now_fn or datetime.now
        self._rng = rng or random.Random()
        self._recent_titles: deque[str] = deque(maxlen=3)

    def _pool_for_slot(self, slot: str) -> tuple[WarmMessage, ...]:
        mapping = {
            "morning": _MORNING_MESSAGES,
            "midday": _MIDDAY_MESSAGES,
            "afternoon": _AFTERNOON_MESSAGES,
            "evening": _EVENING_MESSAGES,
            "late_night": _LATE_NIGHT_MESSAGES,
        }
        return mapping.get(slot, ()) + _GENERAL_MESSAGES

    def next_message(
        self,
        interval_minutes: int = 10,
        break_seconds: int = 20,
    ) -> WarmMessage:
        slot = time_slot_for_hour(self._now_fn().hour)
        pool = self._pool_for_slot(slot)
        candidates = [m for m in pool if m.title not in self._recent_titles]
        if not candidates:
            candidates = list(pool)
        picked = self._rng.choice(candidates)
        self._recent_titles.append(picked.title)
        fmt = {"interval": interval_minutes, "break_sec": break_seconds}
        return WarmMessage(
            title=picked.title.format(**fmt),
            subtitle=picked.subtitle.format(**fmt),
            complete_text=picked.complete_text.format(**fmt),
        )
