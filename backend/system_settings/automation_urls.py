from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .application_skills import ApplicationSkillViewSet
from .automation_elements import AutomationElementViewSet
from .automation_plans import AutomationPlanViewSet
from .automation_reports import WorkerReportView
from .automation_tasks import AutomationTaskViewSet, WorkerClaimView, WorkerUpdateView, WorkerVisionView
from .execution_nodes import ExecutionNodeConnectView, ExecutionNodeHeartbeatView, ExecutionNodeViewSet


router = SimpleRouter()
router.register('application-skills', ApplicationSkillViewSet, basename='application-skill')
router.register('elements', AutomationElementViewSet, basename='automation-element')
router.register('execution-nodes', ExecutionNodeViewSet, basename='execution-node')
router.register('tasks', AutomationTaskViewSet, basename='automation-task')
router.register('plans', AutomationPlanViewSet, basename='automation-plan')

urlpatterns = [
    path('worker/connect/', ExecutionNodeConnectView.as_view(), name='execution-node-connect'),
    path('heartbeat/', ExecutionNodeHeartbeatView.as_view(), name='execution-node-heartbeat'),
    path('worker/claim/', WorkerClaimView.as_view(), name='automation-worker-claim'),
    path('worker/tasks/<int:task_id>/report/<int:case_id>/', WorkerReportView.as_view(), name='automation-worker-report'),
    path('worker/tasks/<int:task_id>/vision/', WorkerVisionView.as_view(), name='automation-worker-vision'),
    path('worker/tasks/<int:task_id>/', WorkerUpdateView.as_view(), name='automation-worker-update'),
    path('', include(router.urls)),
]
