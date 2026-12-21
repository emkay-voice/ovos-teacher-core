"""The teacher's screens go as answers to the conversation (#81): on a HiveMind
satellite the house delivers only what names the device in ``destination``,
as ``speak`` does. GUIInterface does it for GUI messages from ovos-bus-client
2.11.30a1; teacher-core does it for the face and expect_answer, and keeps a
repeating screen answering the conversation it started in."""
import pytest
from ovos_utils.fakebus import FakeBus
from ovos_bus_client.apis.gui import GUIInterface
from ovos_bus_client.message import Message

from examples.capitals import CapitalsTeacherSkill

PEER = "kitchen::abc"
GUI_ANSWERS = hasattr(GUIInterface, "_gui_message")      # ovos-bus-client >= 2.11.30a1
needs_gui_answers = pytest.mark.skipif(not GUI_ANSWERS, reason="GUIInterface sends GUI messages without context")


@pytest.fixture
def skill(tmp_path):
    s = CapitalsTeacherSkill(bus=FakeBus(), skill_id="capitals-example.test")
    s.settings["learners_file"] = str(tmp_path / "learners.json")
    s.initialize()
    s.sent = []
    for t in ("gui.value.set", "gui.page.show", "ovos.face.expression", "ovos.teacher.expect_answer"):
        s.bus.on(t, lambda m: s.sent.append(Message.deserialize(m) if isinstance(m, str) else m))
    return s


def asked():
    """What a handler gets in the house: the intent service's answer to the
    satellite's sentence – the satellite in destination, its session."""
    return Message("capitals-example.test:lesson", {},
                   {"source": "skills", "destination": [PEER], "session": {"session_id": "kitchen"}})


def handle(skill, do):
    def handler(message):          # dig_for_message finds it here, as in a real handler
        do()
    handler(asked())


def to_the_device(m):
    return m.context.get("destination") == [PEER] and m.context["session"]["session_id"] == "kitchen"


def test_face_answers_the_conversation(skill):
    handle(skill, lambda: skill._send_face({"name": "happy", "seconds": 3}))
    face = [m for m in skill.sent if m.msg_type == "ovos.face.expression"]
    assert face and to_the_device(face[0])
    assert face[0].context["skill_id"] == "capitals-example.test"


def test_expect_answer_answers_the_conversation(skill):
    handle(skill, lambda: skill._answer_hint("en-US", "text"))
    hint = [m for m in skill.sent if m.msg_type == "ovos.teacher.expect_answer"]
    assert hint and to_the_device(hint[0])


@needs_gui_answers
def test_board_answers_the_conversation(skill):
    handle(skill, lambda: skill._show_svg("<svg xmlns='http://www.w3.org/2000/svg'/>"))
    shown = [m for m in skill.sent if m.msg_type in ("gui.value.set", "gui.page.show")]
    assert {m.msg_type for m in shown} == {"gui.value.set", "gui.page.show"}
    assert all(to_the_device(m) for m in shown)


@needs_gui_answers
def test_repeating_screen_keeps_answering_the_conversation(skill):
    turns = iter(range(100))
    board = lambda: {"title": f"Sky {next(turns)}", "lines": ["*"]}   # a new picture each turn
    handle(skill, lambda: skill.show_repeating(board, every=60))
    skill.sent.clear()
    # a tick from the scheduler: its own message is on the stack, not the conversation's
    skill._repeat_tick(Message("capitals-example.test:teacher_repeating", {}, {"session": {"session_id": "default"}}))
    shown = [m for m in skill.sent if m.msg_type == "gui.value.set"]
    assert shown and all(to_the_device(m) for m in shown)
    skill.stop_repeating()


def test_no_conversation_goes_as_before(skill):
    skill._send_face({"name": "happy", "seconds": 3})
    face = [m for m in skill.sent if m.msg_type == "ovos.face.expression"]
    assert face and PEER not in (face[0].context.get("destination") or [])
    assert face[0].context["skill_id"] == "capitals-example.test"
