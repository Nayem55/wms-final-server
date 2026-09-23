from django.urls import include, path

urlpatterns = [
    path("health/", include("apps.core.urls.health")),
    path("v1/auth/", include("apps.users.urls.auth")),
    path("v1/users/", include("apps.users.urls.users")),
    path("v1/media/", include("apps.core.urls.media")),
    path("v1/catalog/", include("apps.catalog.urls.api")),
    path("v1/outlets/", include("apps.outlets.urls.api")),
    path("v1/inventory/", include("apps.inventory.urls.api")),
    path("v1/sales/", include("apps.sales.urls.api")),
    path("v1/finance/", include("apps.finance.urls.api")),
    path("v1/targets/", include("apps.targets.urls.api")),
    path("v1/tdda/", include("apps.tdda.urls.api")),
]
