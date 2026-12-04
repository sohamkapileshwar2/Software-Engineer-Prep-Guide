import pytest

from app.domain.validation import MAX_LONG_URL_LENGTH, validate_long_url
from app.errors import InvalidLongUrl

OWN_HOST = "sho.rt"


@pytest.mark.parametrize(
    "long_url",
    [
        "http://example.com",
        "https://example.com/a/b?c=d#e",
        "HTTPS://Example.com",
        "https://user@example.com:8443/path",
        "http://[2001:db8::1]/",
        "https://not-sho.rt/page",
        "https://sho.rt.example.com",
        "https://example.com/?next=https://sho.rt/abc1234",
    ],
)
def test_t3_6_http_and_https_urls_pass(long_url):
    validate_long_url(long_url, OWN_HOST)


@pytest.mark.parametrize(
    "long_url",
    [
        "",
        "example.com",
        "//example.com",
        "ftp://example.com",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://",
        "https:///path",
        "https://:80",
        "https:example.com",
        "http://[invalid",
        "https://example.com:abc",
        "https://example.com:99999",
        "https://exa mple.com",
        " https://example.com",
        "https://example.com/\r\nSet-Cookie: a=b",
        "https://example.com/\t",
        "https://example.com\\@sho.rt",
    ],
)
def test_t3_6_other_schemes_missing_hosts_and_bad_urls_are_rejected(long_url):
    with pytest.raises(InvalidLongUrl):
        validate_long_url(long_url, OWN_HOST)


def url_of_length(length: int) -> str:
    prefix = "https://example.com/"
    return prefix + "a" * (length - len(prefix))


def test_t3_7_length_limit():
    assert MAX_LONG_URL_LENGTH == 2048
    validate_long_url(url_of_length(2048), OWN_HOST)

    with pytest.raises(InvalidLongUrl, match="2048"):
        validate_long_url(url_of_length(2049), OWN_HOST)


@pytest.mark.parametrize(
    "long_url",
    [
        "https://sho.rt",
        "http://SHO.RT/abc1234",
        "https://Sho.Rt:9999/x",
        "https://sho.rt./abc1234",
        "https://user:pass@sho.rt",
    ],
)
def test_t3_8_the_services_own_domain_is_rejected(long_url):
    with pytest.raises(InvalidLongUrl, match="own domain"):
        validate_long_url(long_url, OWN_HOST)
