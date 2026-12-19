from backend.database import get_connection

FILTERS = {"preferred_gender": 2, "min_age": 18, "max_age": 30, "preferred_city_id": 1}


def test_update_filters_without_header(client):
    response = client.put("/api/v1/filters", json=FILTERS)
    assert response.status_code == 401


def test_get_filters_without_header(client):
    response = client.get("/api/v1/filters")
    assert response.status_code == 401


def test_filters(client, create_user):
    telegram_id = 900000014
    _, headers = create_user(telegram_id)

    response = client.get("/api/v1/filters", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "preferred_gender": None,
        "min_age": None,
        "max_age": None,
        "preferred_city_id": None,
    }

    response = client.put("/api/v1/filters", headers=headers, json=FILTERS)
    assert response.status_code == 200
    assert response.json() == FILTERS

    invalid_values = [
        {"preferred_gender": 3},
        {"min_age": 17},
        {"max_age": 16},
        {"min_age": 35, "max_age": 25},
        {"preferred_city_id": 999999999},
        {"min_age": "18"},
        {"preferred_gender": True},
    ]

    for invalid in invalid_values:
        response = client.put(
            "/api/v1/filters", headers=headers, json={**FILTERS, **invalid}
        )
        assert response.status_code == 422, invalid

    response = client.get("/api/v1/filters", headers=headers)
    assert response.status_code == 200
    assert response.json() == FILTERS

    new_filters = {
        "preferred_gender": 0,
        "min_age": 20,
        "max_age": 35,
        "preferred_city_id": 2,
    }

    response = client.put("/api/v1/filters", headers=headers, json=new_filters)
    assert response.status_code == 200
    assert response.json() == new_filters

    with get_connection() as conn:
        result = conn.execute(
            """
            SELECT preferred_gender,
                   min_age,
                   max_age,
                   preferred_city_id,
                   status
            FROM users
            WHERE telegram_id = %s
            """,
            (telegram_id,),
        ).fetchone()

    assert result == (0, 20, 35, 2, 0)


def test_filters_follow_profile_city(client, create_user):
    _, headers = create_user(900000724)
    for city_id in (11, 2):
        response = client.patch("/api/v1/profile", headers=headers, json={"city_id": city_id})
        assert response.status_code == 200
        assert client.get("/api/v1/filters", headers=headers).json()["preferred_city_id"] == city_id
        response = client.put("/api/v1/filters", headers=headers, json=FILTERS)
        assert response.json()["preferred_city_id"] == city_id
