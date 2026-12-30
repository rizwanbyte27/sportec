"""P5-39: public-page polish (entry numbers, scorers, medal tables, two live matches)."""

import re

import pytest
from django.conf import settings
from django.urls import reverse

from apps.competition import events
from apps.competition.models import Match
from apps.meet import services as meet
from apps.meet.models import StatType
from apps.meet.tests.factories import department, event
from apps.web.tests.test_fixtures_and_awards import AWARDS, FIXTURES, won_with_rosters
from apps.web.tests.test_live import live_match

pytestmark = pytest.mark.django_db


def page(client, url):
    """The page's HTML with its whitespace flattened, so tests don't depend on line breaks."""
    return re.sub(r"\s+", " ", client.get(url).content.decode())


def built_css():
    return (settings.BASE_DIR / "static" / "css" / "sportec.css").read_text(encoding="utf-8")


def pill(number):
    return rf'<span class="badge [^"]*"><span class="sr-only">entry </span>{number}</span>'


# ── Entry numbers beside a score ─────────────────────────


def test_a_list_row_keeps_the_entry_number_apart_from_the_score(client, college_admin):
    """ "COMP 1 1–0" read like 11–0."""
    match = live_match(college_admin, "chess")
    Match.objects.filter(pk=match.pk).update(home_score=1)

    html = page(client, FIXTURES)

    for code in ("COMP", "MECH"):
        assert re.search(rf'<span class="dept">{code}</span> {pill(1)}', html), code
    assert "COMP 1 <" not in html and ">COMP 1</span>" not in html


def test_a_live_card_keeps_the_entry_number_apart_from_the_score(client, college_admin):
    live_match(college_admin, "chess")

    html = page(client, reverse("web:live"))

    for code in ("COMP", "MECH"):
        assert re.search(rf'<p class="side text-3xl"> ?{code} {pill(1)} ?</p>', html), code
    assert 'aria-label="COMP 1: 0, MECH 1: 0, Chess (Men)"' in html


def test_a_team_event_shows_no_entry_number(client, college_admin):
    live_match(college_admin, "football")

    for url in (FIXTURES, reverse("web:live")):
        html = page(client, url)
        assert "COMP" in html and '<span class="sr-only">entry </span>' not in html, url


# ── Scorers on a live card ───────────────────────────────


def test_the_first_ball_stays_beside_the_scorers_name(client, college_admin):
    """ "Scorer not recorded" filled the narrow column and dropped its ball to the next line."""
    match = live_match(college_admin, "football")
    goal = StatType.objects.get(sport=match.event.sport, code="GOAL")
    for team, minute in ((match.home_team, 9), (match.away_team, 33)):
        events.record_event(
            actor=college_admin, match=match, stat_type=goal, team=team, minute=minute
        )

    html = page(client, reverse("web:live"))

    lines = re.findall(
        r'<span class="flex max-w-full min-w-0 [^"]*">'  # one row that never wraps
        r'<span class="min-w-0 ([^"]*)">Scorer not recorded</span>'
        r'<span class="flex shrink-0">',
        html,
    )
    assert len(lines) == 2
    assert "text-right" not in lines[0] and "text-right" in lines[1]


# ── Mr. and Ms. Sportec ──────────────────────────────────


def test_phones_read_events_played_under_the_name_instead_of_in_a_column(client, college_admin):
    won_with_rosters(college_admin)

    html = page(client, AWARDS)

    assert html.count('<td class="hidden sm:table-cell cell num">1</td>') == 4
    assert re.search(r'<th [^>]*class="[^"]*hidden sm:table-cell[^"]*"><abbr title="Events', html)
    assert len(re.findall(r'<span class="block [^"]*sm:hidden">1 event played</span>', html)) == 4


def test_both_medal_cards_are_equally_tall_with_the_empty_one_centred(client, college_admin):
    won_with_rosters(college_admin)  # men only

    html = page(client, AWARDS)

    assert "grid items-stretch gap-6 xl:grid-cols-2" in html
    ms = html[html.index('aria-labelledby="ms-heading"') - 80 :]
    assert re.match(r'.*?<section class="card overflow-x-auto flex flex-col" aria-lab', ms)
    assert re.search(r'<p class="m-auto [^"]*text-center[^"]*">No medals yet\.</p>', ms)


# ── My department, team page, table headings ────────────


def test_my_department_says_what_it_does_and_ties_the_words_to_the_picker(client, college_admin):
    live_match(college_admin, "football")

    for url in (FIXTURES, reverse("web:today")):
        html = page(client, url)
        assert 'aria-describedby="my-department-help"' in html, url
        assert html.count('id="my-department-help"') == 1, url
        assert "without hiding the others. Remembered on this device." in html, url


def test_the_team_page_puts_the_short_code_in_a_pill_above_the_name(client, college_admin):
    team = meet.create_team(
        actor=college_admin, event=event("chess"), department=department("COMP")
    )

    html = page(client, team.get_absolute_url())

    code = re.search(r'<span class="badge [^"]*">COMP 1</span></p> <h1 [^>]*>([^<]*)</h1>', html)
    assert code and code[1] == "Computer Engineering"


def test_shortened_headings_have_no_dotted_underline_but_keep_their_meaning(client):
    assert "th abbr{text-decoration-line:none}" in built_css()
    assert '<abbr title="Events won">Won</abbr>' in page(client, reverse("web:championship"))


# ── Two live matches ─────────────────────────────────────


def test_two_live_matches_share_the_width_and_neither_is_the_big_card():
    css = built_css()

    assert "#live-section:has(>article:first-child:nth-last-child(2)){grid-template-columns:" in css
    # Every rule that makes the first card wide or big leaves out a pair.
    big = re.findall(r"#live-section>article:first-child([^,{]*)\{", css)
    assert big and all(":not(:nth-last-child(2))" in r or r == ":only-child" for r in big), big


def test_an_even_number_of_live_cards_leaves_no_gap_on_a_tablet():
    assert re.search(
        r"\(max-width:1023\.98px\)\{#live-section>article:nth-child\(2n ?\+ ?4\):last-child"
        r"\{grid-column:span 2\}",
        built_css(),
    )
