import logging
import operator
import re
from functools import reduce

from django.conf import settings
from django.db.models import Q
from rest_framework.filters import BaseFilterBackend
from rest_framework.relations import ManyRelatedField, SlugRelatedField
from rest_framework.serializers import ListSerializer, Serializer

from .utils import get_param

logger = logging.getLogger(__name__)

ALL_LOOKUPS = '__all__'


def is_valid_regex(regex):
    """helper function that checks regex for validity"""
    try:
        re.compile(regex)
        return True
    except re.error:
        return False


def f_search_q(f, search_value, search_regex=False):
    """helper function that returns a Q-object for a search value"""
    qs = []
    if search_value and search_value != 'false':
        if search_regex:
            if is_valid_regex(search_value):
                for x in f['name']:
                    qs.append(Q(**{'%s__iregex' % x: search_value}))
        else:
            for x in f['name']:
                qs.append(Q(**{'%s__icontains' % x: search_value}))
    return reduce(operator.or_, qs, Q())


def get_serializer_lookups(serializer, prefix=''):
    """return the ORM lookups matching the readable fields of a serializer"""
    lookups = set()
    for field in serializer.fields.values():
        if getattr(field, 'write_only', False):
            continue
        child = field
        if isinstance(field, ListSerializer):
            child = field.child
        elif isinstance(field, ManyRelatedField):
            child = field.child_relation
        if field.source == '*':
            if isinstance(child, Serializer):
                lookups |= get_serializer_lookups(child, prefix)
            continue
        path = prefix + field.source.replace('.', '__')
        lookups.add(path)
        if isinstance(child, SlugRelatedField):
            lookups.add(path + '__' + child.slug_field.replace('.', '__'))
        if isinstance(child, Serializer):
            lookups |= get_serializer_lookups(child, path + '__')
    return lookups


class DatatablesBaseFilterBackend(BaseFilterBackend):
    """Base class for definining your own DatatablesFilterBackend classes"""

    def check_renderer_format(self, request):
        return request.accepted_renderer.format == 'datatables'

    def parse_datatables_query(self, request, view):
        """parse request.query_params into a list of fields and orderings and
        global search parameters (value and regex)"""
        ret = {}
        ret['fields'] = self.get_fields(request)
        ret['search_value'] = get_param(request, 'search[value]')
        ret['search_regex'] = get_param(request, 'search[regex]') == 'true'
        return ret

    def get_fields(self, request):
        """called by parse_query_params to get the list of fields"""
        fields = []
        i = 0
        while True:
            col = 'columns[%d][%s]'
            data = get_param(request, col % (i, 'data'))
            if data == "":  # null or empty string on datatables (JS) side
                fields.append({'searchable': False, 'orderable': False})
                i += 1
                continue
            # break out only when there are no more fields to get.
            if data is None:
                break
            name = get_param(request, col % (i, 'name'))
            if not name:
                name = data
            search_col = col % (i, 'search')
            # to be able to search across multiple fields (e.g. to search
            # through concatenated names), we create a list of the name field,
            # replacing dot notation with double-underscores and splitting
            # along the commas.
            field = {
                'name': [
                    n.strip() for n in name.replace('.', '__').split(',')
                ],
                'data': data,
                'searchable': get_param(
                    request, col % (i, 'searchable')
                ) == 'true',
                'orderable': get_param(
                    request, col % (i, 'orderable')
                ) == 'true',
                'search_value': get_param(
                    request, '%s[%s]' % (search_col, 'value')
                ),
                'search_regex': get_param(
                    request, '%s[%s]' % (search_col, 'regex')
                ) == 'true',
            }
            fields.append(field)
            i += 1
        return fields

    def get_ordering_fields(self, request, view, fields):
        """called by parse_query_params to get the ordering

        return value must be a list of tuples.
        (field, dir)

        field is the field to order by and dir is the direction of the
        ordering ('asc' or 'desc').

        """
        ret = []
        i = 0
        while True:
            col = 'order[%d][%s]'
            idx = get_param(request, col % (i, 'column'))
            if idx is None:
                break
            try:
                field = fields[int(idx)]
            except (IndexError, ValueError):
                i += 1
                continue
            if not field['orderable']:
                i += 1
                continue
            dir_ = get_param(request, col % (i, 'dir'), 'asc')
            ret.append((field, dir_))
            i += 1
        return ret

    def get_lookup_fields(self, view):
        """return the view's extra allowed lookups or '__all__'"""
        default = getattr(
            settings, 'REST_FRAMEWORK_DATATABLES', {}
        ).get('LOOKUP_FIELDS', ())
        lookups = getattr(view, 'datatables_lookup_fields', default)
        if isinstance(lookups, str) and lookups != ALL_LOOKUPS:
            lookups = (lookups,)
        return lookups

    def get_view_serializer(self, view):
        if hasattr(view, 'get_serializer'):
            try:
                return view.get_serializer()
            except AssertionError:
                return None
        serializer_class = getattr(view, 'serializer_class', None)
        if serializer_class is None:
            return None
        return serializer_class(context={'view': view})

    def get_allowed_lookups(self, request, view):
        """return the set of lookups clients may filter or order on, or None
        if every lookup is allowed"""
        lookups = self.get_lookup_fields(view)
        if lookups == ALL_LOOKUPS:
            return None
        allowed = {lookup.replace('.', '__') for lookup in lookups}
        serializer = self.get_view_serializer(view)
        if serializer is not None:
            allowed |= get_serializer_lookups(serializer)
        return allowed

    def restrict_fields(self, request, view, fields):
        """make columns using a lookup that is not allowed unsearchable and
        unorderable"""
        allowed = self.get_allowed_lookups(request, view)
        if allowed is None:
            return fields
        for field in fields:
            if not (field['searchable'] or field['orderable']):
                continue
            rejected = [n for n in field.get('name', ()) if n not in allowed]
            if rejected:
                logger.warning(
                    '%s: column %r ignored, lookup(s) %r not allowed. '
                    'Add them to datatables_lookup_fields to allow them.',
                    view.__class__.__name__, field['data'], rejected
                )
                field['searchable'] = False
                field['orderable'] = False
        return fields

    def set_count_before(self, view, total_count):
        # set the queryset count as an attribute of the view for later
        # TODO: find a better way than this hack
        setattr(view, '_datatables_total_count', total_count)

    def set_count_after(self, view, filtered_count):
        """called by filter_queryset to store the ordering after the filter
        operations

        """
        # set the queryset count as an attribute of the view for later
        # TODO: maybe find a better way than this hack ?
        setattr(view, '_datatables_filtered_count', filtered_count)

    def append_additional_ordering(self, ordering, view):
        if len(ordering):
            if hasattr(view, 'datatables_additional_order_by'):
                additional = view.datatables_additional_order_by
                # Django will actually only take the first occurrence if the
                # same column is added multiple times in an order_by, but it
                # feels cleaner to double check for duplicate anyway.
                if not any((o[1:] if o[0] == '-' else o) == additional
                           for o in ordering):
                    ordering.append(additional)


class DatatablesFilterBackend(DatatablesBaseFilterBackend):
    """
    Filter that works with datatables params.
    """

    def parse_datatables_query(self, request, view):
        ret = super().parse_datatables_query(request, view)
        ret['fields'] = self.restrict_fields(request, view, ret['fields'])
        return ret

    def filter_queryset(self, request, queryset, view):
        """filter the queryset

        subclasses overriding this method should make sure to do all
        necessary steps

        -  Return unfiltered queryset if accepted renderer format is
           not 'datatables' (via `check_renderer_format`)

        - store the counts before and after filtering with
          `set_count_before` and `set_count_after`

        - respect ordering (in `ordering` key of parsed datatables
          query)

        """
        if not self.check_renderer_format(request):
            return queryset

        total_count = view.get_queryset().count()
        self.set_count_before(view, total_count)

        if len(getattr(view, 'filter_backends', [])) > 1:
            # case of a view with more than 1 filter backend
            filtered_count_before = queryset.count()
        else:
            filtered_count_before = total_count

        datatables_query = self.parse_datatables_query(request, view)

        q = self.get_q(datatables_query)
        if q:
            queryset = queryset.filter(q).distinct()
            filtered_count = queryset.count()
        else:
            filtered_count = filtered_count_before
        self.set_count_after(view, filtered_count)

        ordering = self.get_ordering(request, view, datatables_query['fields'])
        if ordering:
            queryset = queryset.order_by(*ordering)

        return queryset

    def get_q(self, datatables_query):
        q = Q()
        initial_q = Q()
        for f in datatables_query['fields']:
            if not f['searchable']:
                continue
            q |= f_search_q(f,
                            datatables_query['search_value'],
                            datatables_query['search_regex'])
            initial_q &= f_search_q(f,
                                    f.get('search_value'),
                                    f.get('search_regex', False))
        q &= initial_q
        return q

    def get_ordering(self, request, view, fields):
        """called by parse_query_params to get the ordering

        return value must be a valid list of arguments for order_by on
        a queryset

        """
        ordering = []
        for field, dir_ in self.get_ordering_fields(request, view, fields):
            ordering.append('%s%s' % (
                '-' if dir_ == 'desc' else '',
                field['name'][0]
            ))
        self.append_additional_ordering(ordering, view)
        return ordering
