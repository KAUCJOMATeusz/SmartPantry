import pytest
from models import DryProduct, FoodProduct, PerishableProduct, deserialize_product


def test_abstract_food_product_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError):
        FoodProduct(1, "Test", 1, "szt", 5)  # type: ignore

@pytest.mark.parametrize("bad_temp", [4.1, 10.0, 25.0])
def test_perishable_product_invalid_temp_raises(bad_temp: float) -> None:
    with pytest.raises(ValueError, match="4.0°C"):
        PerishableProduct(1, "Mleko", 1, "l", 5, storage_temp=bad_temp)

@pytest.mark.parametrize("bad_humidity", [-1, 101, 150])
def test_dry_product_invalid_humidity_raises(bad_humidity: int) -> None:
    with pytest.raises(ValueError, match="0-100%"):
        DryProduct(1, "Mąka", 1, "kg", 30, max_humidity=bad_humidity)

@pytest.mark.parametrize("bad_unit", ["sztuka", "litr", "dag", ""])
def test_product_invalid_unit_raises(bad_unit: str) -> None:
    with pytest.raises(ValueError, match="Niedozwolona jednostka"):
        DryProduct(1, "Chleb", 1, bad_unit, 3)

@pytest.mark.parametrize(
    "days_left, expected_score",
    [
        (0, 100),
        (1, 90),
        (5, 50),
        (9, 10),
        (20, 10),
    ],
    ids=["expired_today", "1_day", "5_days", "9_days", "20_days"],
)
def test_perishable_spoilage_urgency_score(days_left: int, expected_score: int) -> None:
    mleko = PerishableProduct(1, "Mleko", 2, "l", expiry_days=days_left, storage_temp=2.0)
    assert mleko.spoilage_urgency_score(days_left) == expected_score

def test_product_round_trip_serialization() -> None:
    oryginal = PerishableProduct(
        product_id=7,
        name="Jogurt Naturalny",
        quantity=3,
        unit="szt",
        expiry_days=4,
        exp_date="2027-05-10",
        weight=150.0,
        storage_temp=3.5,
    )
    slownik = oryginal.to_dict()
    odtworzony = deserialize_product(slownik)

    assert isinstance(odtworzony, PerishableProduct)
    assert odtworzony.product_id == 7
    assert odtworzony.name == "Jogurt Naturalny"
    assert odtworzony.storage_temp == 3.5

def test_deserialize_unknown_type_raises() -> None:
    with pytest.raises(ValueError, match="Nieznany dyskryminator"):
        deserialize_product({"type": "frozen", "name": "Lody", "quantity": 1, "unit": "szt"})
