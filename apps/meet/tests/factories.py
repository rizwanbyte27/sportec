"""Test data builders (factory_boy). Seeded departments and events are looked up, not created."""

import factory
from django.utils import timezone

from apps.meet.models import Department, Event, Gender, Player, Year


def department(code: str) -> Department:
    return Department.objects.get(short_code=code)


def event(sport: str, gender: str = Gender.MEN, discipline: str = "") -> Event:
    return Event.objects.get(sport__code=sport, gender=gender, discipline=discipline)


class PlayerFactory(factory.django.DjangoModelFactory):
    """An eligible male COMP student by default; override any field."""

    class Meta:
        model = Player

    full_name = factory.Sequence(lambda n: f"Player {n}")
    roll_number = factory.Sequence(lambda n: f"21CE{n:04d}")
    department = factory.LazyFunction(lambda: department("COMP"))
    gender = Gender.MEN
    year = Year.TE
    eligibility_confirmed = True
    eligibility_confirmed_at = factory.LazyFunction(timezone.now)
