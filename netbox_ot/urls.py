from django.urls import include, path
from django.views.generic import RedirectView

from utilities.urls import get_model_urls

from . import reports, views
from .steps.check import CheckStep
from .steps.connections import ConnectionRowView, ConnectionsStep, NamesView
from .steps.devices import DeviceRowView, DevicesStep, DeviceStateView, NetworksView
from .steps.people import PeopleStep
from .steps.suggestions import SuggestionsView
from .steps.system import LocationStateView

urlpatterns = [
    path('systems/', include(get_model_urls('netbox_ot', 'otsystem', detail=False))),
    path('systems/<int:pk>/', include(get_model_urls('netbox_ot', 'otsystem'))),
    # The steps after the first, which is the system's own edit page.
    path('systems/<int:pk>/devices/', DevicesStep.as_view(), name='otsystem_devices'),
    path('systems/<int:pk>/connections/', ConnectionsStep.as_view(), name='otsystem_connections'),
    path('systems/<int:pk>/people/', PeopleStep.as_view(), name='otsystem_people'),
    path('systems/<int:pk>/check/', CheckStep.as_view(), name='otsystem_check'),
    # Parts of a step, fetched while it is being filled in.
    path('systems/<int:pk>/devices/row/', DeviceRowView.as_view(), name='otsystem_device_row'),
    path('systems/<int:pk>/devices/state/', DeviceStateView.as_view(), name='otsystem_device_state'),
    path('systems/<int:pk>/devices/networks/', NetworksView.as_view(), name='otsystem_networks'),
    path(
        'systems/<int:pk>/connections/row/<str:kind>/', ConnectionRowView.as_view(), name='otsystem_connection_row',
    ),
    path('systems/<int:pk>/connections/names/', NamesView.as_view(), name='otsystem_names'),
    path('systems/<int:pk>/suggestions/<str:kind>/', SuggestionsView.as_view(), name='otsystem_suggestions'),
    path('location-state/', LocationStateView.as_view(), name='location_state'),
    path('system-kinds/', include(get_model_urls('netbox_ot', 'systemkind', detail=False))),
    path('system-kinds/<int:pk>/', include(get_model_urls('netbox_ot', 'systemkind'))),
    path('protocols/', include(get_model_urls('netbox_ot', 'protocol', detail=False))),
    path('protocols/<int:pk>/', include(get_model_urls('netbox_ot', 'protocol'))),
    path('zones/', include(get_model_urls('netbox_ot', 'zone', detail=False))),
    path('zones/starter/', views.StarterZonesView.as_view(), name='zone_starter'),
    path('zones/<int:pk>/', include(get_model_urls('netbox_ot', 'zone'))),
    path('conduits/', include(get_model_urls('netbox_ot', 'conduit', detail=False))),
    path('conduits/<int:pk>/', include(get_model_urls('netbox_ot', 'conduit'))),
    path('data-flows/', include(get_model_urls('netbox_ot', 'dataflow', detail=False))),
    path('data-flows/<int:pk>/', include(get_model_urls('netbox_ot', 'dataflow'))),
    path('data-flows/<int:pk>/confirm-path/', views.DataFlowConfirmPathView.as_view(), name='dataflow_confirm_path'),

    path('devices/<int:pk>/add-to-system/', views.DeviceAddToSystemView.as_view(), name='device_add_to_system'),
    path(
        'virtual-machines/<int:pk>/add-to-system/', views.VirtualMachineAddToSystemView.as_view(),
        name='virtualmachine_add_to_system',
    ),
    path('prefixes/set-zone/', views.SetZoneView.as_view(), name='prefix_set_zone'),

    path('plant/', reports.PlantView.as_view(), name='plant'),
    path('reports/findings/', reports.FindingsView.as_view(), name='report_findings'),
    path('reports/audit/', reports.AuditView.as_view(), name='report_audit'),

    # Where these pages were before; bookmarks keep working.
    path('topology/', RedirectView.as_view(pattern_name='plugins:netbox_ot:plant')),
    path('reports/remote-access/', RedirectView.as_view(url='../../data-flows/?purpose=remote_access')),
]
