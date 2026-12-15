from django.test import Client, TestCase

from availability.domain.enums import ContentType
from availability.models import ProviderContent, Source
from tracker.models import Provider


CANDIDATES = "/api/admin/provider-content/candidates/"


class CandidateAdminPaginationTests(TestCase):
    def test_rejects_malformed_pagination(self):
        client = Client(raise_request_exception=False)
        for param in ("page", "page_size"):
            with self.subTest(param=param):
                response = client.get(CANDIDATES, {param: "invalid"})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {"error": "page and page_size must be integers"})

    def test_accepts_integer_pagination_and_clamps_page_size(self):
        provider = Provider.objects.create(slug="pagination-fixture", name="Pagination fixture")
        source = Source.objects.create(slug="pagination-fixture", name="Pagination fixture")
        for number in (1, 2):
            ProviderContent.objects.create(
                provider=provider,
                source=source,
                provider_content_id=str(number),
                content_type=ContentType.MOVIE,
                title=f"Fixture {number}",
            )

        for page_size in ("1", "0"):
            with self.subTest(page_size=page_size):
                response = self.client.get(CANDIDATES, {"page": "2", "page_size": page_size})
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                self.assertEqual(payload["page"], 2)
                self.assertEqual(payload["pages"], 2)
                self.assertEqual(payload["total_items"], 2)
                self.assertEqual(len(payload["items"]), 1)
