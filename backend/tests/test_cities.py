def test_city_search_without_header(client):
    response = client.get("/api/v1/cities", params={"q": "Перм"})
    assert response.status_code == 401


def test_city_search(client, create_user):
    _, headers = create_user(900000013)

    for query in ("Перм", "ПЕРМЬ", "  пермь  "):
        response = client.get("/api/v1/cities", headers=headers, params={"q": query})
        assert response.status_code == 200
        assert {"id": 1, "name": "Пермь"} in response.json()
        assert len(response.json()) <= 20

    for query in ("zzzz_nonexistent_city", "%"):
        response = client.get("/api/v1/cities", headers=headers, params={"q": query})
        assert response.status_code == 200
        assert response.json() == []

    response = client.get("/api/v1/cities", headers=headers, params={"q": "   "})
    assert response.status_code == 422
