import django_filters

from .models import Post


class PostFilter(django_filters.FilterSet):
    author = django_filters.CharFilter(
        field_name="author__username",
        lookup_expr="iexact",
    )
    created_on = django_filters.DateFilter(
        field_name="created_at",
        lookup_expr="date",
    )
    created_after = django_filters.DateFilter(
        field_name="created_at",
        lookup_expr="date__gte",
    )
    created_before = django_filters.DateFilter(
        field_name="created_at",
        lookup_expr="date__lte",
    )

    class Meta:
        model = Post
        fields = ["author", "created_on", "created_after", "created_before"]
