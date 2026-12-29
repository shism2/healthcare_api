import pytest

from demomed_risk.scoring import assess_patient, build_alert_lists


def patient(**overrides):
    healthy = {"patient_id": "P1", "blood_pressure": "110/70", "temperature": 98.6, "age": 30}
    return healthy | overrides


@pytest.mark.parametrize(
    ("reading", "score"),
    [
        ("119/79", 0),
        ("120/79", 1),
        ("129/79", 1),
        ("130/79", 2),
        ("139/79", 2),
        ("140/79", 3),
        ("119/80", 2),
        ("119/89", 2),
        ("119/90", 3),
        # Systolic and diastolic in different stages: the higher stage wins.
        ("125/85", 2),
        ("125/95", 3),
        ("135/95", 3),
        ("150/70", 3),
        ("150/85", 3),
        (" 120 / 80 ", 2),
    ],
)
def test_blood_pressure_stages(reading, score):
    result = assess_patient(patient(blood_pressure=reading))
    assert (result.bp_score, result.invalid_fields) == (score, ())


@pytest.mark.parametrize(
    ("temperature", "score", "fever"),
    [
        (99.5, 0, False),
        (99.59, 0, False),  # The brief leaves 99.5-99.6 undefined; fever starts at 99.6.
        (99.6, 1, True),
        (100.9, 1, True),
        (100.95, 1, True),  # Also undefined in the brief; high fever starts at 101.0.
        (101.0, 2, True),
        ("101.0", 2, True),
    ],
)
def test_temperature_bands(temperature, score, fever):
    result = assess_patient(patient(temperature=temperature))
    assert (result.temp_score, result.has_fever, result.invalid_fields) == (score, fever, ())


@pytest.mark.parametrize(("age", "score"), [(0, 0), (39, 0), (40, 1), (65, 1), (66, 2), ("66", 2)])
def test_age_bands(age, score):
    result = assess_patient(patient(age=age))
    assert (result.age_score, result.invalid_fields) == (score, ())


BAD_NUMBERS = [None, "", "  ", "N/A", "invalid", "nan", float("nan"), float("inf"), -1, True, []]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        *[("blood_pressure", v) for v in ("150/", "/90", "/", "INVALID", "INVALID_BP_FORMAT")],
        *[("blood_pressure", v) for v in ("N/A", "", None, 120, "120/80/60", "-120/80", "120")],
        *[("temperature", v) for v in ("TEMP_ERROR", *BAD_NUMBERS)],
        *[("age", v) for v in ("fifty-three", "unknown", *BAD_NUMBERS)],
    ],
)
def test_invalid_values_score_zero_and_are_flagged(field, value):
    result = assess_patient(patient(**{field: value}))
    assert (result.total, result.has_fever, result.invalid_fields) == (0, False, (field,))


@pytest.mark.parametrize("field", ["blood_pressure", "temperature", "age"])
def test_absent_field_is_flagged(field):
    record = patient()
    del record[field]
    assert assess_patient(record).invalid_fields == (field,)


def test_alert_lists():
    records = [
        patient(patient_id="P4", blood_pressure="150/95", age=70),  # 3 + 2 = 5
        patient(patient_id="P3", blood_pressure="150/95", age=50),  # 3 + 1 = 4, on the threshold
        patient(patient_id="P2", blood_pressure="150/95"),  # 3, just under
        # Bad data in one field must not hide risk or fever found in the others.
        patient(patient_id="P1", blood_pressure="N/A", temperature=102, age=70),  # 0 + 2 + 2 = 4
    ]
    alerts = build_alert_lists(assess_patient(r) for r in records)
    assert alerts.high_risk_patients == ["P1", "P3", "P4"]
    assert alerts.fever_patients == ["P1"]
    assert alerts.data_quality_issues == ["P1"]
