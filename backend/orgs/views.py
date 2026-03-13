from rest_framework import permissions, viewsets

from .models import Department
from .serializers import DepartmentSerializer
from accounts.permissions import IsPasswordChangeDone


class DepartmentViewSet(viewsets.ModelViewSet):
    queryset = Department.objects.all().order_by('name')
    serializer_class = DepartmentSerializer
    permission_classes = [permissions.IsAuthenticated, IsPasswordChangeDone]
    search_fields = ['name', 'description']
