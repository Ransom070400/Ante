"""Tests for telling speech meant for the robot from background talk."""

import pytest

from ante.attention import FOLLOW_UP_S, Attention


@pytest.mark.parametrize(
    ("transcript", "addressed"),
    [
        ("Hey Reachy, how are you?", True),
        ("Hi, Richie.", True),
        ("Riachi Mini, tell me a joke.", True),
        ("Reagi Mini", True),
        ("Ritchie, can you go to sleep?", True),
        ("Hallo Ritschi, wie geht's?", True),
        ("Hola Ríchi, ¿qué hora es?", True),
        ("Ci sono dei rischi", False),
        ("Il est riche", False),
        ("John.", False),
        ("He is very rich, you know", False),
        ("Can you reach the shelf?", False),
        ("So tomorrow I won't shoot the video.", False),
    ],
)
def test_the_name_is_recognised_however_it_is_spelled(transcript: str, addressed: bool) -> None:
    """Transcription rarely spells Reachy right, and ordinary words must not count."""
    assert Attention(lambda: False).is_addressed(transcript) is addressed


def test_a_conversation_goes_on_without_the_name_until_it_goes_quiet() -> None:
    """Follow-ups count from the end of the robot's own voice, judged by when the person began to speak."""
    now = [100.0]
    attention = Attention(lambda: False, clock=lambda: now[0])
    attention.spoke(2.0)
    attention.spoke(3.0)

    now[0] = 105.0 + FOLLOW_UP_S - 0.1
    attention.speech_started()
    now[0] += 20.0  # a long sentence
    assert attention.is_addressed("and what about tomorrow")

    now[0] += FOLLOW_UP_S + 1.0
    attention.speech_started()
    assert not attention.is_addressed("and what about tomorrow")


def test_someone_known_facing_the_robot_alone_needs_no_name() -> None:
    """Looking at the robot is enough."""
    assert Attention(lambda: True).is_addressed("What time is it?")
