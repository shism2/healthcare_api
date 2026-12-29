"""Risk scoring rules. Pure functions with no I/O."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .parsing import parse_blood_pressure, parse_number

HIGH_RISK_THRESHOLD = 4
FEVER_THRESHOLD_F = 99.6
HIGH_FEVER_THRESHOLD_F = 101.0


@dataclass(frozen=True)
class Assessment:
    patient_id: str
    bp_score: int
    temp_score: int
    age_score: int
    has_fever: bool
    invalid_fields: tuple[str, ...]

    @property
    def total(self) -> int:
        return self.bp_score + self.temp_score + self.age_score

    @property
    def is_high_risk(self) -> bool:
        return self.total >= HIGH_RISK_THRESHOLD


@dataclass(frozen=True)
class AlertLists:
    high_risk_patients: list[str]
    fever_patients: list[str]
    data_quality_issues: list[str]


def score_blood_pressure(reading: tuple[float, float] | None) -> int:
    if reading is None:
        return 0
    systolic, diastolic = reading
    # Checking the highest stage first means the worse of the two values wins.
    if systolic >= 140 or diastolic >= 90:
        return 3
    if systolic >= 130 or diastolic >= 80:
        return 2
    if systolic >= 120:
        return 1
    return 0


def score_temperature(temperature: float | None) -> int:
    if temperature is None or temperature < FEVER_THRESHOLD_F:
        return 0
    return 2 if temperature >= HIGH_FEVER_THRESHOLD_F else 1


def score_age(age: float | None) -> int:
    if age is None or age < 40:
        return 0
    return 2 if age > 65 else 1


def assess_patient(record: Mapping[str, object]) -> Assessment:
    blood_pressure = parse_blood_pressure(record.get("blood_pressure"))
    temperature = parse_number(record.get("temperature"))
    age = parse_number(record.get("age"))
    parsed = {"blood_pressure": blood_pressure, "temperature": temperature, "age": age}
    return Assessment(
        patient_id=str(record["patient_id"]),
        bp_score=score_blood_pressure(blood_pressure),
        temp_score=score_temperature(temperature),
        age_score=score_age(age),
        has_fever=temperature is not None and temperature >= FEVER_THRESHOLD_F,
        invalid_fields=tuple(name for name, value in parsed.items() if value is None),
    )


def build_alert_lists(assessments: Iterable[Assessment]) -> AlertLists:
    ordered = sorted(assessments, key=lambda a: a.patient_id)
    return AlertLists(
        high_risk_patients=[a.patient_id for a in ordered if a.is_high_risk],
        fever_patients=[a.patient_id for a in ordered if a.has_fever],
        data_quality_issues=[a.patient_id for a in ordered if a.invalid_fields],
    )
