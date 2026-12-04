from netbox.api.routers import NetBoxRouter

from . import views

router = NetBoxRouter()
router.register('systems', views.OTSystemViewSet)
router.register('zones', views.ZoneViewSet)
router.register('conduits', views.ConduitViewSet)
router.register('data-flows', views.DataFlowViewSet)
router.register('remote-access', views.RemoteAccessViewSet)

urlpatterns = router.urls
