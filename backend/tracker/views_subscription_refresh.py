from collections import defaultdict

from django.db import DatabaseError
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Provider
from .services import provider_status
from .services.entitlement_selections import viewer_id
from .services.rate_limit import rate_limiter_for
from .services.refresh_requests import request_catalogue_refresh
from .services.source_policy import is_policy_metered


@api_view(['POST'])
def subscription_refresh(request):
    results = []
    by_source = defaultdict(list)
    try:
        providers = Provider.objects.filter(subscriptions__user_id=viewer_id(request)).order_by('slug')
        source_map = provider_status.catalogue_source_map()
        for provider in providers:
            row = {'slug': provider.slug, 'name': provider.name}
            results.append(row)
            if not provider.is_enabled:
                row.update(result='skipped', reason='Service is disabled.')
                continue

            kind, source = provider_status.refresh_target(provider, source_map)
            if kind == provider_status.SCRAPER:
                row.update(result='skipped', reason='Refresh this scraper from its own card.')
            elif kind != provider_status.CATALOGUE:
                row.update(result='skipped', reason='No collector is available.')
            elif is_policy_metered(source) or rate_limiter_for(source).metered:
                row.update(result='skipped', reason='This source uses a metered API.')
            else:
                by_source[source].append(row)

        if by_source:
            for work in request_catalogue_refresh(list(by_source)):
                for row in by_source[work.source]:
                    row.update(result='already_running' if work.status == 'running' else 'queued',
                               work_id=work.id)
    except DatabaseError:
        return Response({'error': 'Could not confirm that the refresh was queued. Try again.'}, status=503)
    return Response({'results': results}, status=202)
