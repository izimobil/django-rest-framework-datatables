from albums.models import Album
from albums.serializers import AlbumSerializer
from rest_framework_datatables.filters import get_serializer_lookups

from django.urls import path
from django.test.utils import override_settings
from django.test import TestCase

from rest_framework import serializers
from rest_framework.generics import ListAPIView
from rest_framework.test import (
    APIClient,
)
from rest_framework.filters import BaseFilterBackend
from rest_framework.views import APIView
from rest_framework_datatables.pagination import (
    DatatablesLimitOffsetPagination,
)
from rest_framework_datatables.filters import DatatablesFilterBackend


class AlbumSlugSerializer(serializers.ModelSerializer):
    artist = serializers.SlugRelatedField(slug_field='name', read_only=True)
    genres = serializers.SlugRelatedField(
        slug_field='name', many=True, read_only=True)

    class Meta:
        model = Album
        fields = ('rank', 'name', 'artist', 'genres')


class GenreNameSerializer(serializers.Serializer):
    name = serializers.CharField()


class AlbumDetailsSerializer(serializers.Serializer):
    rank = serializers.IntegerField()
    year = serializers.IntegerField()


class AlbumNestedSerializer(serializers.ModelSerializer):
    genres = GenreNameSerializer(many=True, read_only=True)
    details = AlbumDetailsSerializer(source='*', read_only=True)
    secret = serializers.CharField(write_only=True)

    class Meta:
        model = Album
        fields = ('name', 'genres', 'details', 'secret')


class CustomFilterBackend(BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        return queryset.filter(name__istartswith='a')


class TestFilterTestCase(TestCase):
    class TestAPIView(ListAPIView):
        serializer_class = AlbumSerializer
        pagination_class = DatatablesLimitOffsetPagination
        datatables_additional_order_by = 'year'

        def get_queryset(self):
            return Album.objects.all()


    class TestAPIView2(ListAPIView):
        serializer_class = AlbumSerializer
        filter_backends = [CustomFilterBackend, DatatablesFilterBackend]

        def get_queryset(self):
            return Album.objects.all()

    class TestAPIView3(ListAPIView):
        serializer_class = AlbumSerializer
        filter_backends = [DatatablesFilterBackend]
        datatables_lookup_fields = ('genres.name',)

        def get_queryset(self):
            return Album.objects.all()

    class TestAPIView4(ListAPIView):
        serializer_class = AlbumSerializer
        filter_backends = [DatatablesFilterBackend]

        def get_queryset(self):
            return Album.objects.all()

    class TestAPIView5(TestAPIView4):
        datatables_lookup_fields = '__all__'

    class TestAPIView6(TestAPIView4):
        serializer_class = AlbumSlugSerializer

    fixtures = ['test_data']

    def setUp(self):
        self.client = APIClient()

    @override_settings(ROOT_URLCONF=__name__)
    def test_additional_order_by(self):
        response = self.client.get('/api/additionalorderby/?format=datatables&draw=1&columns[0][data]=rank&columns[0][name]=&columns[0][searchable]=true&columns[0][orderable]=true&columns[0][search][value]=&columns[0][search][regex]=false&columns[1][data]=artist_name&columns[1][name]=artist.name&columns[1][searchable]=true&columns[1][orderable]=true&columns[1][search][value]=&columns[1][search][regex]=false&columns[2][data]=name&columns[2][name]=&columns[2][searchable]=true&columns[2][orderable]=true&columns[2][search][value]=&columns[2][search][regex]=false&order[0][column]=1&order[0][dir]=desc&start=4&length=1&search[value]=&search[regex]=false')
        # Would be "Sgt. Pepper's Lonely Hearts Club Band" without the additional order by
        expected = (15, 15, 'Rubber Soul')
        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal'], result['data'][0]['name']), expected)

    @override_settings(ROOT_URLCONF=__name__)
    def test_multiple_filters_backend1(self):
        response = self.client.get('/api/multiplefilterbackends/?format=datatables&columns[0][data]=name&columns[0][searchable]=true&columns[1][data]=artist__name&columns[1][searchable]=true&search[value]=are+you+exp')
        expected = (1, 15, 'Are You Experienced')
        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal'], result['data'][0]['name']), expected)

    @override_settings(ROOT_URLCONF=__name__)
    def test_multiple_filters_backend2(self):
        response = self.client.get('/api/multiplefilterbackends/?format=datatables&columns[0][data]=name&columns[0][searchable]=true&columns[1][data]=artist__name&columns[1][searchable]=true&search[value]=white')
        expected = (0, 15)
        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), expected)

    @override_settings(ROOT_URLCONF=__name__)
    def test_search_over_filters_backend1(self):
        """Search over all columns

        Searches should be made over all columns data
        (It can be manual tested on 'Full example with foreign key and many to many relation' table)

        """
        response = self.client.get('/api/filter/albums/?format=datatables&length=10&columns[0][data]=rank&columns[0][searchable]=false&columns[1][data]=artist.name&columns[1][searchable]=true&columns[2][data]=name&columns[2][searchable]=true&columns[3][data]=year&columns[3][searchable]=true&columns[3][search][value]=1966&columns[4][data]=genres.name&columns[4][searchable]=true&search[value]=Blues')
        expected = (1, 15)

        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), expected)

    @override_settings(ROOT_URLCONF=__name__)
    def test_search_over_filters_backend2(self):
        response = self.client.get('/api/filter/albums/?format=datatables&length=10&columns[0][data]=rank&columns[0][searchable]=false&columns[1][data]=artist.name&columns[1][searchable]=true&columns[2][data]=name&columns[2][searchable]=true&columns[3][data]=year&columns[3][searchable]=true&columns[3][search][value]=1967&columns[4][data]=genres.name&columns[4][searchable]=true&search[value]=Velvet')
        expected = (1, 15)

        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), expected)

    def test_serializer_lookups(self):
        lookups = get_serializer_lookups(AlbumSerializer())
        expected = {'rank', 'name', 'year', 'artist', 'artist__id', 'artist__name'}
        self.assertEqual(lookups, expected)

    def test_serializer_lookups_slug_related_field(self):
        lookups = get_serializer_lookups(AlbumSlugSerializer())
        expected = {'rank', 'name', 'artist', 'artist__name', 'genres', 'genres__name'}
        self.assertEqual(lookups, expected)

    def test_serializer_lookups_nested(self):
        lookups = get_serializer_lookups(AlbumNestedSerializer())
        expected = {'name', 'genres', 'genres__name', 'rank', 'year'}
        self.assertEqual(lookups, expected)

    def test_lookup_fields_string(self):
        view = self.TestAPIView4()
        view.datatables_lookup_fields = 'genres__name'
        lookups = DatatablesFilterBackend().get_lookup_fields(view)
        self.assertEqual(lookups, ('genres__name',))

    def test_view_serializer(self):
        backend = DatatablesFilterBackend()
        self.assertIsNone(backend.get_view_serializer(ListAPIView()))
        self.assertIsNone(backend.get_view_serializer(APIView()))
        view = APIView()
        view.serializer_class = AlbumSerializer
        self.assertIsInstance(backend.get_view_serializer(view), AlbumSerializer)

    @override_settings(ROOT_URLCONF=__name__)
    def test_lookup_allowed_by_slug_related_field(self):
        response = self.client.get('/api/lookups/slug/?format=datatables&columns[0][data]=genres&columns[0][name]=genres.name&columns[0][searchable]=true&columns[0][search][value]=Blues')
        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), (4, 15))

    @override_settings(ROOT_URLCONF=__name__)
    def test_lookup_not_allowed_search(self):
        with self.assertLogs('rest_framework_datatables.filters', 'WARNING'):
            response = self.client.get('/api/lookups/default/?format=datatables&columns[0][data]=genres&columns[0][name]=genres.name&columns[0][searchable]=true&columns[0][search][value]=Blues')
        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), (15, 15))

    @override_settings(ROOT_URLCONF=__name__)
    def test_lookup_not_allowed_global_search(self):
        response = self.client.get('/api/lookups/default/?format=datatables&columns[0][data]=artist&columns[0][name]=artist__password&columns[0][searchable]=true&search[value]=^a&search[regex]=true')
        result = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), (15, 15))

    @override_settings(ROOT_URLCONF=__name__)
    def test_lookup_not_allowed_in_multiple_names(self):
        response = self.client.get('/api/lookups/default/?format=datatables&columns[0][data]=name&columns[0][name]=name,genres__name&columns[0][searchable]=true&columns[0][search][value]=Blues')
        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), (15, 15))

    @override_settings(ROOT_URLCONF=__name__)
    def test_lookup_not_allowed_ordering(self):
        response = self.client.get('/api/lookups/default/?format=datatables&keep=name&columns[0][data]=artist&columns[0][name]=artist__pk&columns[0][orderable]=true&order[0][column]=0&order[0][dir]=desc')
        result = response.json()
        self.assertEqual(result['data'][0]['name'], 'Abbey Road')

    @override_settings(ROOT_URLCONF=__name__)
    def test_lookup_allowed_by_serializer(self):
        response = self.client.get('/api/lookups/default/?format=datatables&columns[0][data]=artist.name&columns[0][name]=artist.name&columns[0][searchable]=true&columns[0][search][value]=Beatles')
        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), (5, 15))

    @override_settings(ROOT_URLCONF=__name__)
    def test_lookup_allowed_by_view(self):
        response = self.client.get('/api/filter/albums/?format=datatables&columns[0][data]=genres&columns[0][name]=genres.name&columns[0][searchable]=true&columns[0][search][value]=Blues')
        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), (4, 15))

    @override_settings(ROOT_URLCONF=__name__)
    def test_lookup_all_allowed_by_view(self):
        response = self.client.get('/api/lookups/all/?format=datatables&columns[0][data]=genres&columns[0][name]=genres.name&columns[0][searchable]=true&columns[0][search][value]=Blues')
        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), (4, 15))

    @override_settings(ROOT_URLCONF=__name__, REST_FRAMEWORK_DATATABLES={'LOOKUP_FIELDS': '__all__'})
    def test_lookup_all_allowed_by_settings(self):
        response = self.client.get('/api/lookups/default/?format=datatables&columns[0][data]=genres&columns[0][name]=genres.name&columns[0][searchable]=true&columns[0][search][value]=Blues')
        result = response.json()
        self.assertEqual((result['recordsFiltered'], result['recordsTotal']), (4, 15))


urlpatterns = [
    path('api/additionalorderby/', TestFilterTestCase.TestAPIView.as_view()),
    path('api/multiplefilterbackends/', TestFilterTestCase.TestAPIView2.as_view()),
    path('api/filter/albums/', TestFilterTestCase.TestAPIView3.as_view()),
    path('api/lookups/default/', TestFilterTestCase.TestAPIView4.as_view()),
    path('api/lookups/all/', TestFilterTestCase.TestAPIView5.as_view()),
    path('api/lookups/slug/', TestFilterTestCase.TestAPIView6.as_view()),
]
