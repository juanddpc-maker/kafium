import httpx
import pytest

from app.modules.settings.maps_link import coords_in, is_maps_link, resolve


def test_only_google_maps_links_are_accepted() -> None:
    assert is_maps_link("https://maps.app.goo.gl/AbC123xyz")
    assert is_maps_link("https://www.google.com/maps/place/Caf%C3%A9/@32.53,-117.03,17z")
    assert is_maps_link("https://www.google.com.mx/maps?q=32.5,-117.0")
    assert is_maps_link("https://goo.gl/maps/abc")
    for bad in (
        "http://maps.app.goo.gl/AbC",  # not https
        "https://goo.gl/abc",  # not a maps short link
        "https://evil.com/maps/@1,2",
        "https://www.google.com.evil.com/maps",
        "https://user@www.google.com/maps",
        "https://www.google.com:8443/maps",
        "https://www.google.com/search?q=cafe",
        "javascript:alert(1)",
    ):
        assert not is_maps_link(bad), bad


def test_coordinates_are_read_from_full_links() -> None:
    place = (
        "https://www.google.com/maps/place/Border+House/@32.5300000,-117.0400000,17z/"
        "data=!3m1!4b1!4m6!3m5!1s0x0:0x0!8m2!3d32.5317123!4d-117.0382456"
    )
    assert coords_in(place) == (32.531712, -117.038246)  # the place, not the map centre
    assert coords_in("https://www.google.com/maps/@19.4326,-99.1332,15z") == (19.4326, -99.1332)
    assert coords_in("https://maps.google.com/?q=20.6597,-103.3496") == (20.6597, -103.3496)
    assert coords_in("https://maps.app.goo.gl/AbC123") is None


def test_short_links_follow_redirects_only_to_google() -> None:
    def to_google(request: httpx.Request) -> httpx.Response:
        assert request.method == "HEAD"
        return httpx.Response(
            302, headers={"location": "https://www.google.com/maps/place/X/@32.1,-117.2,17z"}
        )

    with httpx.Client(transport=httpx.MockTransport(to_google)) as c:
        assert resolve("https://maps.app.goo.gl/AbC123", c) == (32.1, -117.2)

    def elsewhere(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://evil.com/maps/@1.5,2.5"})

    with httpx.Client(transport=httpx.MockTransport(elsewhere)) as c:
        assert resolve("https://maps.app.goo.gl/AbC123", c) is None

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network")

    with httpx.Client(transport=httpx.MockTransport(broken)) as c:
        assert resolve("https://maps.app.goo.gl/AbC123", c) is None

    with pytest.raises(ValueError):
        resolve("https://evil.com/x")
