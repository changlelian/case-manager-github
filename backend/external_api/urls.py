from django.urls import path

from .views import (
    ProjectListView, CaseTypeListView, VersionListView, CaseDetailView, CaseListView,
    CommentListView, LogListView, StatisticsView, AssigneeSummaryView, SyncView,
    ExternalNotFoundView,
)


urlpatterns = [
    path('projects', ProjectListView.as_view(), name='external-projects'),
    path('projects/<int:project_id>/case-types', CaseTypeListView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions', VersionListView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/testcases/<int:case_id>', CaseDetailView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/testcases', CaseListView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/comments', CommentListView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/logs', LogListView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/statistics', StatisticsView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/assignee-summary', AssigneeSummaryView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/sync', SyncView.as_view()),
    path('projects/<int:project_id>/unversioned/testcases', CaseListView.as_view()),
    path('projects/<int:project_id>/unversioned/comments', CommentListView.as_view()),
    path('projects/<int:project_id>/unversioned/logs', LogListView.as_view()),
    path('projects/<int:project_id>/unversioned/statistics', StatisticsView.as_view()),
    path('projects/<int:project_id>/unversioned/sync', SyncView.as_view()),
    path('<path:remainder>', ExternalNotFoundView.as_view()),
]
