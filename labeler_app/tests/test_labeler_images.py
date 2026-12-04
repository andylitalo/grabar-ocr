"""Page images as V4 signed URLs (``labeler.images``; Phase 12, "Deploy"). The URLs are
checked against GCS's published V4 test vectors; the signing (IAM ``signBlob`` in the
cloud) is faked, so nothing reaches Google."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from labeler import images
from labeler.app import create_app
from labeler.config import Settings

# From googleapis/conformance-tests, storage/v1/v4_signatures.json (Apache-2.0): the GET
# cases whose only signed header is host, as these URLs are made. The signature is the
# vector's, returned by the fake signer once the string to sign matches.
EMAIL = "test-iam-credentials@dummy-project-id.iam.gserviceaccount.com"
VECTORS = [
    (
        "test-bucket",
        "test-object",
        10,
        "2019-02-01T09:00:00Z",
        "00e2fb794ea93d7adb703edaebdd509821fcc7d4f1a79ac5c8d2b394df109320",
        "95e6a13d43a1d1962e667f17397f2b80ac9bdd1669210d5e08e0135df9dff4e56113485dbe429ca226648"
        "7b9d1796ebdee2d7cf682a6ef3bb9fbb4c351686fba90d7b621cf1c4eb1fdf126460dd25fa0837dfdde0a"
        "9fd98662ce60844c458448fb2b352c203d9969cb74efa4bdb742287744a4f2308afa4af0e0773f55e32e9"
        "2973619249214b97283b2daa14195244444e33f938138d1e5f561088ce8011f4986dda33a556412594db7"
        "c12fc40e1ff3f1bedeb7a42f5bcda0b9567f17f65855f65071fabb88ea12371877f3f77f10e1466fff6ff"
        "6973b74a933322ff0949ce357e20abe96c3dd5cfab42c9c83e740a4d32b9e11e146f0eb3404d2e975896f74",
    ),
    (
        "test-bucket",
        "test-object",
        20,
        "2019-03-01T09:00:00Z",
        "779f19fdb6fd381390e2d5af04947cf21750277ee3c20e0c97b7e46a1dff8907",
        "9669ed5b10664dc594c758296580662912cf4bcc5a4ba0b6bf055bcbf6f34eed7bdad664f534962174a92"
        "4741a0c273a4f67bc1847cef20192a6beab44223bd9d4fbbd749c407b79997598c30f82ddc269ff47ec09"
        "fa3afe74e00616d438df0d96a7d8ad0adacfad1dc3286f864d924fe919fb0dce45d3d975c5afe8e13af2d"
        "b9cc37ba77835f92f7669b61e94c6d562196c1274529e76cfff1564cc2cad7d5387dc8e12f7a5dfd92568"
        "5fe92c30b43709eee29fa2f66067472cee5423d1a3a4182fe8cea75c9329d181dc6acad7c393cd04f8bf5"
        "bc0515127d8ebd65d80c08e19ad03316053ea60033fd1b1fd85a69c576415da3bf0a3718d9ea6d03e0d66f0",
    ),
    (
        "test-bucket2",
        "test-object2",
        10,
        "2019-02-01T09:00:00Z",
        "a139afbf35ac30e9864f63197f79609731ab1b0ca166e2a456dba156fcd3f9ce",
        "36e3d58dfd3ec1d2dd2f24b5ee372a71e811ffaa2162a2b871d26728d0354270bc116face87127532969c"
        "4a3967ed05b7309af741e19c7202f3167aa8c2ac420b61417d6451442bb91d7c822cd17be8783f01e0537"
        "2769c88913561d27e6660dd8259f0081a71f831be6c50283626cbf04494ac10c394b29bb3bce74ab91548"
        "f58a37118a452693cf0483d77561fc9cac8f1765d2c724994cca46a83517a10157ee0347a233a2aaeae6e"
        "6ab5e204ff8fc5f54f90a3efdb8301d9fff5475d58cd05b181affd657f48203f4fb133c3a3d355b8eefbd"
        "10d5a0a5fd70d06e9515460ad74e22334b2cba4b29cae4f6f285cdb92d8f3126d7a1479ca3bdb69c207d860",
    ),
    (  # "Forward Slashes should not be stripped": slashes kept, & encoded
        "test-bucket",
        "/path/with/slashes/under_score/amper&sand/file.ext",
        10,
        "2019-02-01T09:00:00Z",
        "63c601ecd6ccfec84f1113fc906609cbdf7651395f4300cecd96ddd2c35164f8",
        "2db8b70e3f85b39be7824f6d02be31af2e6a2eb63f6bb41254851f7ef51bdad8963a9d2b254f8379c1780"
        "c8e6898be002d4100a0abd3d45f1437687fed65d15dd237c3a6f3c399c64ffd4e4cea7ef1c2f0391d35ec"
        "beeaf3e3148d23c6f24c839cfcd92c1496332f5bfbbf1ed1e957eb45fad57df24828c96cf243eec23fba0"
        "14d277c22a572708beb355888c5a8c0047cb3015d7f62cc90285676e7e34626fd0ce9ba5e0da39fc3de00"
        "35cc3ad120c46cb73db87246ae123f7a342c235e9480bd7d7e00c13b1e1bb7be5e2bce74d59a535051724"
        "63b48aefeedb48281d90874aa4177c881d3596ed1067f02eaac13d810a7aed234c41978b1394d0ce3662f76",
    ),
]


@pytest.mark.parametrize("bucket,name,seconds,at,digest,signature", VECTORS)
def test_signed_urls_match_the_gcs_v4_vectors(bucket, name, seconds, at, digest, signature):
    at = datetime.fromisoformat(at.replace("Z", "+00:00"))
    stamp = at.strftime("%Y%m%dT%H%M%SZ")
    expected_to_sign = (
        f"GOOG4-RSA-SHA256\n{stamp}\n{stamp[:8]}/auto/storage/goog4_request\n{digest}"
    ).encode()

    def sign(blob: bytes) -> bytes:
        assert blob == expected_to_sign
        return bytes.fromhex(signature)

    url = images.signed_url(bucket, name, EMAIL, sign, at, timedelta(seconds=seconds))
    path = name.replace("&", "%26")
    assert url == (
        f"https://storage.googleapis.com/{bucket}/{path}?X-Goog-Algorithm=GOOG4-RSA-SHA256"
        "&X-Goog-Credential=test-iam-credentials%40dummy-project-id.iam.gserviceaccount.com"
        f"%2F{stamp[:8]}%2Fauto%2Fstorage%2Fgoog4_request&X-Goog-Date={stamp}"
        f"&X-Goog-Expires={seconds}&X-Goog-SignedHeaders=host&X-Goog-Signature={signature}"
    )


class Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def test_a_url_is_stable_within_its_window_and_signed_once() -> None:
    signed: list[bytes] = []
    clock = Clock(datetime(2026, 12, 4, 10, 7, 13, tzinfo=UTC))
    store = images.BucketImages(
        "grabar-ocr-labeler-images", "run@x", lambda b: signed.append(b) or b"\x01", clock
    )
    url, expires = store.url("page_520/render.png")
    assert "X-Goog-Date=20261204T100000Z" in url and "X-Goog-Expires=3600" in url
    assert url.startswith("https://storage.googleapis.com/grabar-ocr-labeler-images/page_520/")
    assert expires == datetime(2026, 12, 4, 11, 0, tzinfo=UTC)
    clock.at += timedelta(minutes=22)  # 10:29:13, the same window
    assert store.url("page_520/render.png") == (url, expires)
    assert len(signed) == 1
    clock.at += timedelta(minutes=1)  # 10:30:13, the next window: at least 30 minutes left
    url2, expires2 = store.url("page_520/render.png")
    assert "X-Goog-Date=20261204T103000Z" in url2 and expires2 - clock.at > timedelta(minutes=29)
    assert len(signed) == 2


def test_the_dir_and_the_bucket_are_not_both_set(monkeypatch) -> None:
    monkeypatch.setenv("LABELER_DATABASE_URL", "postgresql://x")
    monkeypatch.setenv("LABELER_IMAGES_DIR", "/tmp/x")
    monkeypatch.setenv("LABELER_IMAGES_BUCKET", "b")
    with pytest.raises(ValueError, match="not both"):
        Settings.from_env()
    monkeypatch.delenv("LABELER_IMAGES_DIR")
    assert Settings.from_env().images_bucket == "b"


@pytest.fixture
def bucket_client(pool, seeded, monkeypatch):
    """The app with page images in the bucket; signing faked. Returns (client, signed)."""
    monkeypatch.delenv("K_SERVICE", raising=False)
    signed: list[bytes] = []

    def signer(self):
        return "run@x", lambda b: signed.append(b) or b"\xab"

    monkeypatch.setattr(images.BucketImages, "_signer", signer)
    settings = Settings(
        database_url="unused",
        auth="dev",
        images_bucket="grabar-ocr-labeler-images",
        rate_limits=False,
    )
    return TestClient(create_app(settings, pool=pool)), signed


def _signed_page(r, page: int) -> None:
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    body = r.json()
    assert body["url"].startswith(
        f"https://storage.googleapis.com/grabar-ocr-labeler-images/page_{page}/render.png?"
    )
    assert body["url"].endswith("&X-Goog-Signature=ab")
    assert datetime.fromisoformat(body["expires"]) > datetime.now(UTC)


def test_the_claim_image_is_a_signed_url_behind_the_checks(bucket_client) -> None:
    client, signed = bucket_client
    alice, bob = {"X-Dev-User": "alice"}, {"X-Dev-User": "bob"}
    cid = client.post("/api/claims", json={"page": 520}, headers=alice).json()["claim"]["id"]
    _signed_page(client.get(f"/api/claims/{cid}/image", headers=alice), 520)
    # someone else's claim: refused before anything is signed
    n = len(signed)
    assert client.get(f"/api/claims/{cid}/image", headers=bob).status_code == 403
    assert len(signed) == n


def test_the_pick_image_is_a_signed_url_for_the_lease_holder(bucket_client, pool) -> None:
    import test_labeler_d2 as d2

    client, signed = bucket_client
    d2._audit_change(client, pool)
    d2.role(pool, "bob", "trusted")
    d2.role(pool, "alice", "trusted")
    item = client.get("/api/pick/next", headers={"X-Dev-User": "bob"}).json()["item"]
    _signed_page(client.get(f"/api/pick/{item['id']}/image", headers={"X-Dev-User": "bob"}), 520)
    n = len(signed)  # not the lease holder: refused before anything is signed
    assert (
        client.get(f"/api/pick/{item['id']}/image", headers={"X-Dev-User": "alice"}).status_code
        == 409
    )
    assert len(signed) == n
