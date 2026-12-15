"""
The Scoring duty board (P5-28b, FR-47): who runs each event, what is live, and who is
recording it. For signed-in admins only: it names people, so nothing here may reach a
public page. Read-only; one query per kind of row, however many events there are.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import EventAssignment, User
from apps.accounts.permissions import managed_events
from apps.meet.models import Event

from .models import Match, PlayerEvent, SetPoint, Status, Substitution
from .together import ago

TOGETHER = timedelta(minutes=5)  # two people recording one match within this: highlighted


@dataclass
class LiveMatch:
    match: Match
    last_by: str  # who last changed the match: a goal, the clock, a squad...
    last_ago: str
    people: list[str]  # everyone who recorded in the last few minutes

    @property
    def clash(self) -> bool:
        return len(self.people) > 1

    @property
    def url(self) -> str:
        return reverse("console:match_score", args=[self.match.pk])


@dataclass
class Duty:
    event: Event
    mine: bool  # this admin may score it
    admins: list[User] = field(default_factory=list)
    live: list[LiveMatch] = field(default_factory=list)
    next_match: Match | None = None

    @property
    def url(self) -> str:
        """Where pressing the event leads: its live match, else the next one to start."""
        if len(self.live) == 1:
            return self.live[0].url
        if self.next_match is not None:
            return reverse("console:match_score", args=[self.next_match.pk])
        return reverse("console:event_fixtures", args=[self.event.pk])


def _recorded_lately(matches: list[Match]) -> dict[int, set[int]]:
    """match id -> the ids of the users who recorded in it in the last few minutes."""
    since = timezone.now() - TOGETHER
    found: dict[int, set[int]] = defaultdict(set)
    recorded = (
        (PlayerEvent, "match"),
        (SetPoint, "match_set__match"),
        (Substitution, "match"),
    )
    for model, match in recorded:
        rows = model.objects.filter(
            **{f"{match}__in": matches}, created_at__gte=since, created_by__isnull=False
        )
        for match_id, user_id in rows.values_list(match, "created_by").distinct().order_by():
            found[match_id].add(user_id)
    return found


def board(user) -> list[Duty]:
    """Every active event: this admin's own first, live ones before the rest."""
    mine = set(managed_events(user).values_list("pk", flat=True))
    duties = {
        event.pk: Duty(event=event, mine=event.pk in mine)
        for event in Event.objects.filter(is_active=True).select_related("sport")
    }
    for row in (
        EventAssignment.objects.filter(event__in=duties, user__is_active=True)
        .select_related("user")
        .order_by("user__full_name")
    ):
        duties[row.event_id].admins.append(row.user)

    matches = list(
        Match.objects.filter(event__in=duties)
        .exclude(status=Status.COMPLETED)
        .select_related(
            "updated_by",
            "home_team__department",
            "home_team__event",
            "away_team__department",
            "away_team__event",
        )
        .order_by(F("scheduled_at").asc(nulls_last=True), "pk")
    )
    live = [match for match in matches if match.status == Status.LIVE]
    lately = _recorded_lately(live)
    names = dict(
        User.objects.filter(pk__in=set().union(*lately.values())).values_list("pk", "full_name")
    )
    for match in matches:
        duty = duties[match.event_id]
        if match.status == Status.LIVE:
            duty.live.append(
                LiveMatch(
                    match=match,
                    last_by=match.updated_by.full_name if match.updated_by else "Someone",
                    last_ago=ago(match.updated_at),
                    people=sorted(names[pk] for pk in lately[match.pk]),
                )
            )
        elif duty.next_match is None:
            duty.next_match = match
    # Stable: within each kind, the events keep their usual order.
    return sorted(duties.values(), key=lambda duty: (not duty.mine, not duty.live))
