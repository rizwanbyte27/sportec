"""Tapping a live score card opens that match's page (timeline, line-ups, scorecard)."""

import pytest
from django.conf import settings

from apps.competition import services
from apps.competition.models import Match
from apps.competition.tests.helpers import live_without_squads
from apps.meet import services as meet
from apps.meet.tests.factories import department, event

pytestmark = pytest.mark.django_db


def live_match(admin):
    ev = event("football")
    home, away = (
        meet.create_team(actor=admin, event=ev, department=department(code))
        for code in ("COMP", "MECH")
    )
    m = services.create_match(
        actor=admin, event=ev, stage=Match.Stage.FINAL, home_team=home, away_team=away
    )
    return live_without_squads(m)


@pytest.mark.parametrize("url", ["/live/", "/", "/events/football/men/"])
def test_every_live_card_links_to_its_match_page(client, college_admin, url):
    m = live_match(college_admin)

    html = client.get(url).content.decode()

    assert f'href="/matches/{m.pk}/"' in html
    assert "COMP v MECH, full match" in html  # what a screen reader says for the link
    assert "Full match →" in html


def test_the_link_covers_the_whole_card():
    card = (settings.BASE_DIR / "templates" / "partials" / "_live_card.html").read_text(
        encoding="utf-8"
    )

    assert 'class="card relative' in card and "after:absolute after:inset-0" in card
