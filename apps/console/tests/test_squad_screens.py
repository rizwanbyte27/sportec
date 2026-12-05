"""P5-20: the squad cards on the console match page, and the public line-ups."""

import pytest
from django.urls import reverse

from apps.accounts.models import EventAssignment
from apps.competition import results, services, squads
from apps.competition.models import SquadMember
from apps.competition.tests.test_results import new_match
from apps.competition.tests.test_squads import entries, fixture, save
from apps.meet.tests.factories import event

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def url(match, name):
    return reverse(f"console:{name}", args=[match.pk])


def post_squad(client, match, team, starters=9, bench=0, follow=True):
    roster = entries(team)
    data = {"team": team.pk}
    for n, entry in enumerate(roster):
        data[f"pick-{entry.pk}"] = (
            "start" if n < starters else "bench" if n < starters + bench else "out"
        )
    return client.post(url(match, "squad_save"), data, follow=follow)


def test_a_scheduled_team_match_shows_both_squad_cards(admin_client, college_admin):
    match = fixture(college_admin)

    html = admin_client.get(url(match, "match_score")).content.decode()

    assert html.count(url(match, "squad_save")) == 2
    assert "Pick exactly 9 starters" in html
    assert html.count("Not saved") == 2
    # Nothing saved anywhere yet: everyone starts on the bench, so the admin picks starters.
    assert html.count('value="bench" class="sr-only" checked') == 22


def test_saving_a_squad_from_the_screen(admin_client, college_admin):
    match = fixture(college_admin)

    response = post_squad(admin_client, match, match.home_team, starters=9, bench=1)

    assert "COMP squad saved: 9 starters, 1 on the bench." in response.content.decode()
    assert SquadMember.objects.filter(match=match).count() == 10


def test_a_wrong_squad_reopens_its_card_with_the_reason(admin_client, college_admin):
    match = fixture(college_admin)

    response = post_squad(admin_client, match, match.home_team, starters=8)

    assert response.context["open_panel"] == f"squad-{match.home_team_id}"
    html = response.content.decode()
    card = html[html.index(f'id="squad-{match.home_team_id}"') :]
    assert "COMP needs exactly 9 starters (8 picked)." in card[: card.index("</details>")]
    assert html.count("needs exactly 9 starters") == 1  # not repeated at the top


def test_start_refused_on_screen_until_both_squads_are_saved(admin_client, college_admin):
    match = fixture(college_admin)
    post_squad(admin_client, match, match.home_team)

    response = admin_client.post(url(match, "match_start"), follow=True)

    assert "Save the squad first: MECH needs 9 starters." in response.content.decode()


def test_a_squad_from_the_last_match_is_filled_in(admin_client, college_admin):
    first = fixture(college_admin)
    save(college_admin, first, first.home_team, starters=9, bench=1)
    second = services.create_match(
        actor=college_admin,
        event=first.event,
        stage="SF",
        home_team=first.home_team,
        away_team=first.away_team,
    )

    html = admin_client.get(url(second, "match_score")).content.decode()

    card = html[html.index(f'id="squad-{second.home_team_id}"') :]
    card = card[: card.index("</details>")]
    assert card.count('value="start" class="sr-only" checked') == 9
    assert "filled in from COMP's last match" in card  # template text: not escaped


def test_live_match_keeps_the_squads_folded(admin_client, college_admin):
    match = fixture(college_admin)
    save(college_admin, match, match.home_team)
    save(college_admin, match, match.away_team)
    results.start_match(actor=college_admin, match=match)

    html = admin_client.get(url(match, "match_score")).content.decode()

    assert f'id="squad-{match.home_team_id}" class="card scroll-mt-24 p-4" >' in html
    assert html.count("Saved</span>") == 2


def test_singles_have_no_squad_cards(admin_client, college_admin):
    match = new_match(college_admin, "chess")  # its roster is its squad (Start takes it)

    html = admin_client.get(url(match, "match_score")).content.decode()

    assert url(match, "squad_save") not in html


def test_sport_admin_outside_the_event_gets_403(client, college_admin, sport_admin):
    match = fixture(college_admin)
    EventAssignment.objects.create(user=sport_admin, event=event("cricket"))
    client.force_login(sport_admin)

    response = post_squad(client, match, match.home_team, follow=False)

    assert response.status_code == 403
    assert not SquadMember.objects.exists()


def test_the_public_match_page_shows_the_line_ups(client, college_admin):
    match = fixture(college_admin)
    save(college_admin, match, match.home_team, starters=9, bench=1)
    save(college_admin, match, match.away_team)
    results.start_match(actor=college_admin, match=match)
    bench_player = entries(match.home_team)[9].player

    html = client.get(f"/matches/{match.pk}/").content.decode()

    assert "Line-ups" in html
    lineups = html[html.index("Line-ups") : html.index("Timeline")]
    assert lineups.count("<li>") == 19  # 9 + 1 + 9
    assert bench_player.full_name in lineups[lineups.index("Bench") :]
    assert bench_player.roll_number not in html  # never roll numbers in public


def test_the_panel_offers_squad_players_only(admin_client, college_admin):
    match = fixture(college_admin)
    save(college_admin, match, match.home_team)
    save(college_admin, match, match.away_team)
    match = results.start_match(actor=college_admin, match=match)
    out = entries(match.home_team)[10].player

    html = admin_client.get(url(match, "match_score")).content.decode()
    panels = html[: html.index('aria-label="Squads"')]

    assert out.full_name not in panels
    assert squads.players_for(match, match.home_team)[0].player.full_name in panels
