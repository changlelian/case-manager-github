from django.urls import path

from .attachments import AttachmentChunkView, AttachmentListView
from .catalog import (
    CaseTypeDetailView, LibraryTotalsView, ModuleStatisticsView, ProjectDetailView,
    ProjectMemberListView, VersionCatalogView, VersionDetailView,
)
from .views import (
    ProjectListView, CaseTypeListView, VersionListView, CaseDetailView, CaseListView,
    CommentListView, LogListView, StatisticsView, AssigneeSummaryView, SyncView,
    ExternalNotFoundView, UnversionedCaseDetailView,
)


urlpatterns = [
    path('projects', ProjectListView.as_view(), name='external-projects'),
    path('projects/<int:project_id>', ProjectDetailView.as_view()),
    path('projects/<int:project_id>/members', ProjectMemberListView.as_view()),
    path('library-totals', LibraryTotalsView.as_view()),
    path('projects/<int:project_id>/library-totals', LibraryTotalsView.as_view()),
    path('case-types', CaseTypeListView.as_view()),
    path('versions', VersionCatalogView.as_view()),
    path('projects/<int:project_id>/case-types', CaseTypeListView.as_view()),
    path('projects/<int:project_id>/case-types/<int:case_type_id>', CaseTypeDetailView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions', VersionListView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>', VersionDetailView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/testcases/<int:case_id>', CaseDetailView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/testcases/<int:case_id>/attachments', AttachmentListView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/testcases/<int:case_id>/attachments/<int:attachment_id>/content', AttachmentChunkView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/testcases', CaseListView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/comments', CommentListView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/logs', LogListView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/statistics', StatisticsView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/module-statistics', ModuleStatisticsView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/assignee-summary', AssigneeSummaryView.as_view()),
    path('projects/<int:project_id>/libraries/<str:library>/versions/<int:version_id>/sync', SyncView.as_view()),
    path('projects/<int:project_id>/unversioned/testcases', CaseListView.as_view()),
    path('projects/<int:project_id>/unversioned/testcases/<int:case_id>', UnversionedCaseDetailView.as_view()),
    path('projects/<int:project_id>/unversioned/testcases/<int:case_id>/attachments', AttachmentListView.as_view()),
    path('projects/<int:project_id>/unversioned/testcases/<int:case_id>/attachments/<int:attachment_id>/content', AttachmentChunkView.as_view()),
    path('projects/<int:project_id>/unversioned/comments', CommentListView.as_view()),
    path('projects/<int:project_id>/unversioned/logs', LogListView.as_view()),
    path('projects/<int:project_id>/unversioned/statistics', StatisticsView.as_view()),
    path('projects/<int:project_id>/unversioned/module-statistics', ModuleStatisticsView.as_view()),
    path('projects/<int:project_id>/unversioned/sync', SyncView.as_view()),
    path('<path:remainder>', ExternalNotFoundView.as_view()),
]
