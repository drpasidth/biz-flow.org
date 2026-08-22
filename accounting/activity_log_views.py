"""Tenant activity log book (read-only list for tenant admins)."""

from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

from .activity_log import ACTION_LABELS, CATEGORY_LABELS
from .models import TenantActivityLog
from .permission_middleware import tenant_admin_required
from .views import _list_date_filter_params


def _activity_log_query_params(category, q, filter_params, *, page=None):
    params = {}
    if category:
        params['category'] = category
    if q:
        params['q'] = q
    if filter_params['date_filter'] and filter_params['date_filter'] != 'all':
        params['date_filter'] = filter_params['date_filter']
    if filter_params['start_date']:
        params['start_date'] = filter_params['start_date']
    if filter_params['end_date']:
        params['end_date'] = filter_params['end_date']
    if page:
        params['page'] = page
    return params


@tenant_admin_required
def activity_log_view(request):
    tenant = request.tenant
    category = (request.GET.get('category') or '').strip()
    q = (request.GET.get('q') or '').strip()
    filter_params = _list_date_filter_params(request)

    qs = TenantActivityLog.objects.filter(tenant=tenant).select_related('user')
    if category in dict(TenantActivityLog.CATEGORY_CHOICES):
        qs = qs.filter(category=category)
    if q:
        qs = qs.filter(
            Q(summary__icontains=q)
            | Q(object_label__icontains=q)
            | Q(username__icontains=q)
            | Q(detail__icontains=q)
        )
    if filter_params['filter_start']:
        qs = qs.filter(created_at__date__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        qs = qs.filter(created_at__date__lte=filter_params['filter_end'])

    page = Paginator(qs, 50).get_page(request.GET.get('page') or 1)
    rows = []
    for log in page.object_list:
        rows.append({
            'log': log,
            'category_label': CATEGORY_LABELS.get(log.category, log.category),
            'action_label': ACTION_LABELS.get(log.action, log.action),
        })

    query_params = _activity_log_query_params(category, q, filter_params)
    return render(request, 'accounting/activity_log.html', {
        'section': 'activity_log',
        'page': page,
        'rows': rows,
        'category': category,
        'q': q,
        'category_choices': TenantActivityLog.CATEGORY_CHOICES,
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
        'list_query_string': urlencode(query_params),
    })
