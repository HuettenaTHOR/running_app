def test_seeded_profiles_and_goal(client):
    names = [a["name"] for a in client.get("/api/athletes").json()]
    assert names == ["Frederik", "Hannah"]
    g = client.get("/api/goal").json()
    assert g["name"] == "Mein Laufziel" and g["distance_m"] == 10000


def test_update_goal(client):
    body = {"name": "Testlauf", "race_date": "2027-10-03", "distance_m": 21097, "target_time_s": 7500}
    assert client.put("/api/goal", json=body).json()["target_time_s"] == 7500
    assert client.get("/api/goal").json()["target_time_s"] == 7500


def test_availability_replace_and_validation(client):
    slots = [
        {"weekday": 1},
        {"weekday": 6, "is_long_run": True},
        {"weekday": 4, "athlete_id": 1},
        {"weekday": 1, "athlete_id": 1},  # gleicher Tag, aber solo: erlaubt
    ]
    r = client.put("/api/availability", json=slots)
    assert r.status_code == 200 and len(r.json()) == 4
    assert client.put("/api/availability", json=[{"weekday": 7}]).status_code == 422
    assert client.put("/api/availability", json=[{"weekday": 1}, {"weekday": 1}]).status_code == 422
    two_long = [{"weekday": 5, "is_long_run": True}, {"weekday": 6, "is_long_run": True}]
    assert client.put("/api/availability", json=two_long).status_code == 422


def test_athlete_zones_validation(client):
    ok = client.patch("/api/athletes/1", json={"hr_zone_bounds": [130, 145, 160, 175]})
    assert ok.status_code == 200
    bad = client.patch("/api/athletes/1", json={"hr_zone_bounds": [150, 140, 160, 175]})
    assert bad.status_code == 422
    r = client.patch("/api/athletes/2", json={"constraints_text": "Knie > 15 km"})
    assert r.json()["constraints_text"] == "Knie > 15 km"
