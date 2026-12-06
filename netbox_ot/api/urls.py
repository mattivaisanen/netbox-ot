from netbox.api.routers import NetBoxRouter

from . import views

router = NetBoxRouter()
router.register('system-kinds', views.SystemKindViewSet)
router.register('protocols', views.ProtocolViewSet)
router.register('systems', views.OTSystemViewSet)
router.register('zones', views.ZoneViewSet)
router.register('conduits', views.ConduitViewSet)
router.register('data-flows', views.DataFlowViewSet)

urlpatterns = router.urls
