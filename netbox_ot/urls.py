from django.urls import include, path

from utilities.urls import get_model_urls

from . import reports, views

urlpatterns = [
    path('systems/', include(get_model_urls('netbox_ot', 'otsystem', detail=False))),
    path('systems/<int:pk>/', include(get_model_urls('netbox_ot', 'otsystem'))),
    path('systems/<int:pk>/internal-network/', views.InternalNetworkView.as_view(), name='otsystem_internal_network'),
    path('system-kinds/', include(get_model_urls('netbox_ot', 'systemkind', detail=False))),
    path('system-kinds/<int:pk>/', include(get_model_urls('netbox_ot', 'systemkind'))),
    path('protocols/', include(get_model_urls('netbox_ot', 'protocol', detail=False))),
    path('protocols/<int:pk>/', include(get_model_urls('netbox_ot', 'protocol'))),
    path('zones/', include(get_model_urls('netbox_ot', 'zone', detail=False))),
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

    path('topology/', reports.TopologyView.as_view(), name='topology'),
    path('reports/zone-crossings/', reports.CrossingsReportView.as_view(), name='report_crossings'),
    path('reports/documentation-gaps/', reports.DocumentationGapsView.as_view(), name='report_gaps'),
    path('reports/remote-access/', reports.RemoteAccessReportView.as_view(), name='report_remote_access'),
    path('reports/conduits/', reports.ConduitsReportView.as_view(), name='report_conduits'),
    path('reports/findings/', reports.FindingsView.as_view(), name='report_findings'),
    path('reports/audit/', reports.AuditView.as_view(), name='report_audit'),
]
