import pytest

from app.models.application import Application
from app.services.application_service import ApplicationService
from app.services.lifecycle import ACTIONS, apply_action, state_for

APPLICATION_STATES = ("submitted", "reviewed", "shortlisted", "rejected", "hired")
TRANSITION_METHODS = ("review", "shortlist", "reject", "hire")
VALID_TRANSITIONS = (
    ("submitted", "review", "reviewed"),
    ("reviewed", "shortlist", "shortlisted"),
    ("reviewed", "reject", "rejected"),
    ("shortlisted", "reject", "rejected"),
    ("shortlisted", "hire", "hired"),
)
LEGAL_TRANSITION_PAIRS = {
    (source, action) for source, action, _ in VALID_TRANSITIONS
}
ILLEGAL_TRANSITIONS = tuple(
    (status, action)
    for status in APPLICATION_STATES
    for action in TRANSITION_METHODS
    if (status, action) not in LEGAL_TRANSITION_PAIRS
)
EXPECTED_FLAGS = {
    "submitted": (0, 0, 0, 0),
    "reviewed": (1, 0, 0, 0),
    "shortlisted": (1, 1, 0, 0),
    "rejected": (1, 0, 1, 0),
    "hired": (1, 0, 0, 1),
}
FLAG_FIELDS = (
    "flag_reviewed",
    "flag_shortlisted",
    "flag_rejected",
    "flag_hired",
)


class MockUser:
    def __init__(self, permissions):
        self.permissions = permissions

    def canPerform(self, action, app):
        return action in self.permissions


def make_application(status):
    flags = dict(zip(FLAG_FIELDS, EXPECTED_FLAGS[status]))
    return Application(
        listing_id=1,
        graduate_id=1,
        cover_letter="Cover",
        resume_text="Resume",
        status=status,
        **flags,
    )


def lifecycle_snapshot(application):
    return (
        application.status,
        *(getattr(application, field) for field in FLAG_FIELDS),
    )


@pytest.fixture
def service_for(monkeypatch):
    def create(application):
        service = ApplicationService(application)
        monkeypatch.setattr(service, "_persist", lambda: None)
        return service

    return create


@pytest.mark.parametrize(
    ("initial_status", "action", "expected_status"),
    VALID_TRANSITIONS,
)
def test_legal_transition_updates_status_and_flags(
    service_for, initial_status, action, expected_status
):
    application = make_application(initial_status)
    service = service_for(application)

    getattr(service, action)(MockUser([action]))

    assert lifecycle_snapshot(application) == (
        expected_status,
        *EXPECTED_FLAGS[expected_status],
    )


@pytest.mark.parametrize(
    ("status", "action"),
    ILLEGAL_TRANSITIONS,
)
def test_illegal_transition_leaves_status_and_flags_unchanged(
    service_for, status, action
):
    application = make_application(status)
    service = service_for(application)
    before = lifecycle_snapshot(application)

    with pytest.raises(Exception):  # noqa: B017 - invalid transitions raise base Exception
        getattr(service, action)(MockUser(TRANSITION_METHODS))

    assert lifecycle_snapshot(application) == before


def test_unauthorized_transition_leaves_status_and_flags_unchanged(service_for):
    application = make_application("submitted")
    service = service_for(application)
    before = lifecycle_snapshot(application)

    with pytest.raises(PermissionError):
        service.review(MockUser([]))

    assert lifecycle_snapshot(application) == before


def test_reviewed_application_can_be_rejected(service_for):
    application = make_application("reviewed")
    service = service_for(application)

    service.reject(MockUser(["reject"]))

    assert lifecycle_snapshot(application) == (
        "rejected",
        *EXPECTED_FLAGS["rejected"],
    )


def test_unknown_application_status_is_rejected(service_for):
    application = make_application("submitted")
    application.status = "unknown"

    with pytest.raises(Exception, match="Unknown application status"):
        service_for(application)


def test_unsupported_lifecycle_action_is_not_advertised():
    assert set(ACTIONS) == {
        "mark_reviewed",
        "shortlist",
        "reject",
        "hire",
    }


@pytest.mark.parametrize(
    ("status", "expected_class_name"),
    (
        ("submitted", "SubmittedState"),
        ("reviewed", "ReviewedState"),
        ("shortlisted", "ShortlistedState"),
        ("rejected", "RejectedState"),
        ("hired", "HiredState"),
    ),
)
def test_state_for_returns_the_matching_state(status, expected_class_name):
    assert state_for(status).__class__.__name__ == expected_class_name


def test_state_for_rejects_unknown_status():
    with pytest.raises(Exception, match="unknown application status"):
        state_for("unknown")


def test_apply_action_rejects_unknown_status_without_mutation():
    application = {
        "id": 1,
        "status": "unknown",
        "flag_reviewed": 0,
        "flag_shortlisted": 0,
        "flag_rejected": 0,
        "flag_hired": 0,
    }
    before = dict(application)

    result = apply_action(application, "hire")

    assert result["ok"] is False
    assert "unknown application status" in result["error"]
    assert application == before


def test_apply_action_rejects_unknown_action_without_mutation():
    application = {
        "id": 1,
        "status": "submitted",
        "flag_reviewed": 0,
        "flag_shortlisted": 0,
        "flag_rejected": 0,
        "flag_hired": 0,
    }
    before = dict(application)

    result = apply_action(application, "unsupported")

    assert result["ok"] is False
    assert "unknown action" in result["error"]
    assert application == before


def test_status_not_legacy_flags_selects_the_transition(service_for):
    application = make_application("submitted")
    application.flag_reviewed = 1
    application.flag_hired = 1
    service = service_for(application)

    service.review(MockUser(["review"]))

    assert lifecycle_snapshot(application) == (
        "reviewed",
        *EXPECTED_FLAGS["reviewed"],
    )
